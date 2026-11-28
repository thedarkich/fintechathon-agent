"""Telling customers when something they watch moves sharply, or reaches a price they set (app/market.py's prices).

Who is watched: what the customer holds at the partner broker, what they asked to watch (关注英伟达), and their price
alerts (英伟达跌到140提醒我). After each background refresh, scan() looks at each of those against the latest checked
price: a session's move at least as large as the instrument's sharp threshold (3% for a share, 2% for a fund, 1.5%
for an index) becomes one notification per instrument, session and direction, with what makes it unusual against the
past year; a price alert fires once. The notice goes to the bank app's home page and, within seconds, to the WeChat
Mini Program's chat. It states facts and offers the analysis; it never says buy or sell.
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import clock, market, market_analysis
from app.models import (
    Conversation,
    MarketWatch,
    Message,
    Notification,
    Plan,
    PriceAlert,
    StockPosition,
)

log = logging.getLogger(__name__)


def watched(session: Session, user_id: str) -> set[str]:
    symbols = {w.symbol for w in session.exec(select(MarketWatch).where(MarketWatch.user_id == user_id))}
    symbols |= {p.symbol for p in session.exec(select(StockPosition).where(StockPosition.user_id == user_id, StockPosition.shares > 0))}
    symbols |= {a.symbol for a in session.exec(select(PriceAlert).where(PriceAlert.user_id == user_id, PriceAlert.fired_at.is_(None)))}
    return {s for s in symbols if s in market.BY_SYMBOL}


def session_day(q: dict) -> str:
    if not q.get("at"):
        return "unknown"
    moment = datetime.fromisoformat(q["at"])
    return moment.astimezone(market.local_zone(q["market"], moment.date())).date().isoformat()


def add_once(session: Session, note: Notification, symbol: str) -> bool:
    """A notification under its key, once: the same sharp move or alert is never told twice."""
    if session.exec(select(Notification.id).where(Notification.user_id == note.user_id, Notification.key == note.key)).first():
        return False
    # Written in the same transaction as the unique notification: retries cannot create orphan chats.
    latest_plan = session.exec(select(Plan).where(Plan.user_id == note.user_id)
                               .order_by(Plan.created_at.desc()).limit(1)).first()
    lang = latest_plan.lang if latest_plan and latest_plan.lang in ("zh", "en") else "zh"
    conversation = Conversation(user_id=note.user_id, kind="market_alert")
    session.add(conversation)
    note.conversation_id = conversation.id
    zh = lang == "zh"
    title = note.title if zh else note.title_en
    body = note.body if zh else note.body_en
    session.add(Message(user_id=note.user_id, conversation_id=conversation.id, role="assistant", lang=lang,
                        text=title + "\n\n" + body,
                        summary=f"Market alert for {symbol}. Follow-up analysis refers to {symbol}.",
                        cards=[{"type": "market_alert", "symbol": symbol,
                                "suggestion": note.suggestion, "suggestion_en": note.suggestion_en}]))
    session.add(note)
    return True


def check_user(session: Session, user_id: str) -> int:
    """Adds this customer's notices for sharp moves and reached prices to the session (the caller commits)."""
    told = 0
    at = clock.iso(clock.now(session, user_id))
    for symbol in sorted(watched(session, user_id)):
        instrument = market.BY_SYMBOL[symbol]
        q = market.quote(session, instrument)
        if q is None or not q["checked"] or not q["fresh"]:
            continue
        show = market.price_text(q["price"], q["currency"], q["kind"])
        # a price the customer set
        for alert in session.exec(select(PriceAlert).where(PriceAlert.user_id == user_id, PriceAlert.symbol == symbol,
                                                           PriceAlert.fired_at.is_(None))):
            reached = q["price"] <= alert.price if alert.direction == "below" else q["price"] >= alert.price
            if not reached:
                continue
            target = market.price_text(alert.price, q["currency"], q["kind"])
            word = ("跌到", "fell to") if alert.direction == "below" else ("涨到", "rose to")
            if add_once(session, Notification(
                    user_id=user_id, key=f"price-alert:{alert.id}", at=at, kind="market",
                    title=f"{instrument.name}{word[0]} {show}（提醒价 {target}）",
                    title_en=f"{instrument.name_en} {word[1]} {show} (your alert: {target})",
                    body=f"数据时间 {market.time_text(q['at'], q['market'], 'zh')}，已与第二个数据源核对。不构成投资建议。",
                    body_en=f"As of {market.time_text(q['at'], q['market'], 'en')}, checked against a second source. Not investment advice.",
                    suggestion=f"分析一下{instrument.name}", suggestion_en=f"Analyse {instrument.name_en}"), symbol):
                told += 1
            alert.fired_at = at
            session.add(alert)
        # a sharp move in the session
        if abs(q["change_pct"]) < market_analysis.SHARP.get(q["kind"], 3.0):
            continue
        falling = q["change_pct"] < 0
        bars = market.series(session, instrument, 400)
        m = market_analysis.move(bars, q["kind"]) if bars else None
        context_zh = context_en = ""
        if m and abs(m["change_pct"] - q["change_pct"]) < 0.05:  # the bars end with this same session
            context_zh = f"这是过去 {m['days']} 个交易日里第 {m['rank']} 大的单日{'跌' if falling else '涨'}幅。"
            context_en = f"It is the {market_analysis.ordinal(m['rank'])} largest daily {'fall' if falling else 'rise'} of the past {m['days']} sessions. "
        when = "今天" if q["open"] else "上一交易日"
        if add_once(session, Notification(
                user_id=user_id, key=f"sharp:{symbol}:{session_day(q)}:{'down' if falling else 'up'}", at=at, kind="market",
                title=f"{instrument.name}{when}{'大跌' if falling else '大涨'} {abs(q['change_pct']):.2f}%，现价 {show}",
                title_en=f"{instrument.name_en} {'fell' if falling else 'rose'} {abs(q['change_pct']):.2f}% "
                         f"{'today' if q['open'] else 'in the last session'}, now {show}",
                body=f"数据时间 {market.time_text(q['at'], q['market'], 'zh')}。" + context_zh + "可以让小狐对照它过去一年的走势分析一下。不构成投资建议。",
                body_en=f"As of {market.time_text(q['at'], q['market'], 'en')}. " + context_en + "Ask the assistant to set it against the past year. Not investment advice.",
                suggestion=f"分析一下{instrument.name}", suggestion_en=f"Analyse {instrument.name_en}"), symbol):
            told += 1
    return told


def scan(engine) -> int:
    """Every customer who watches, holds or set an alert: one short transaction each, no network inside."""
    with Session(engine) as session:
        users = {w.user_id for w in session.exec(select(MarketWatch))}
        users |= {p.user_id for p in session.exec(select(StockPosition).where(StockPosition.shares > 0))}
        users |= {a.user_id for a in session.exec(select(PriceAlert).where(PriceAlert.fired_at.is_(None)))}
    told = 0
    for user_id in sorted(users):
        with Session(engine) as session:
            try:
                told += check_user(session, user_id)
                session.commit()
            except IntegrityError:  # the same notice written by a request at the same moment: it is there already
                session.rollback()
            except Exception:
                session.rollback()
                log.exception("market alerts failed for one customer")
    return told

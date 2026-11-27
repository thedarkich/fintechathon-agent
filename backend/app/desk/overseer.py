"""The overseer: puts the technical and news agents together, writes the day's forecast into a hash-chained ledger,
and scores earlier forecasts once their five sessions have passed. All code: the probability, the weights, the words.

Weights. The technical agent's record comes from its walk-forward test (hundreds of past calls); the news agent's can
only start now, because nobody kept last year's headlines for us. Until the news agent has NEWS_TRUSTED scored
forecasts its weight is fixed at NEWS_START; after that each agent's weight follows how far it beat 'always up'.

What it says is a probability with its measured record, never 'buy' or 'sell'.
"""

from __future__ import annotations

import asyncio
import hashlib
import json

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import market
from app.desk import agents, history, news, research, technical
from app.models import DeskForecast

NEWS_START = 0.3
NEWS_TRUSTED = 20
AI = "#ai"  # the agent team's calls are kept under the instrument's symbol with this mark


def _hash(prev: str, row: DeskForecast) -> str:
    body = json.dumps({"symbol": row.symbol, "day": row.day, "horizon": row.horizon, "lean": row.lean, "prob_up": row.prob_up,
                       "tech_score": row.tech_score, "news_score": row.news_score, "close": row.close, "made_at": row.made_at},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256((prev + body).encode()).hexdigest()


def chain_ok(rows: list[DeskForecast]) -> bool:
    prev = ""
    for r in rows:
        if r.prev_hash != prev or r.hash != _hash(prev, r):
            return False
        prev = r.hash
    return True


def ledger(session: Session, symbol: str) -> list[DeskForecast]:
    return list(session.exec(select(DeskForecast).where(DeskForecast.symbol == symbol).order_by(DeskForecast.made_at,
                                                                                                 DeskForecast.day)))


def score_due(session: Session, rows: list[DeskForecast], bars: list[list]) -> None:
    """Outcomes for forecasts whose horizon has passed, from the bars (the outcome is not hashed: code can redo it)."""
    index = {b[0]: i for i, b in enumerate(bars)}
    changed = False
    for r in rows:
        if r.outcome_pct is not None or r.day not in index:
            continue
        i = index[r.day]
        if i + r.horizon >= len(bars):
            continue
        r.outcome_pct = round((bars[i + r.horizon][1] / r.close - 1) * 100, 2)
        r.right = None if r.lean == "flat" else (r.outcome_pct > 0) == (r.lean == "up")
        r.scored_at = bars[i + r.horizon][0]
        session.add(r)
        changed = True
    if changed:
        session.commit()


def record(session: Session, symbol: str, day: str, prob_up: float, lean: str, tech_score: int, news_score: int | None,
           close: float) -> None:
    """Today's forecast, once: the first reading of the session is the one that counts."""
    if session.exec(select(DeskForecast).where(DeskForecast.symbol == symbol, DeskForecast.day == day)).first():
        return
    rows = ledger(session, symbol)
    prev = rows[-1].hash if rows else ""
    row = DeskForecast(symbol=symbol, day=day, lean=lean, prob_up=round(prob_up, 1), tech_score=tech_score,
                       news_score=news_score, close=close, horizon=technical.HORIZON, prev_hash=prev)
    row.hash = _hash(prev, row)
    session.add(row)
    try:
        session.commit()
    except IntegrityError:  # another reader wrote it a moment ago
        session.rollback()


def news_lean(score: int | None) -> str:
    return "flat" if score is None else "up" if score >= 15 else "down" if score <= -15 else "flat"


def news_record(rows: list[DeskForecast]) -> dict:
    scored = [r for r in rows if r.outcome_pct is not None and news_lean(r.news_score) != "flat"]
    hits = sum((r.outcome_pct > 0) == (news_lean(r.news_score) == "up") for r in scored)
    ups = sum(r.outcome_pct > 0 for r in scored)
    n = len(scored)
    return {"forecasts": n, "hits": hits, "hit_pct": round(hits / n * 100) if n else None,
            "base_pct": round(ups / n * 100) if n else None}


def weights(tech: dict | None, news_rec: dict, has_news: bool) -> tuple[float, float]:
    if not has_news:
        return 1.0, 0.0
    if news_rec["forecasts"] < NEWS_TRUSTED or not tech or tech.get("hit_pct") is None:
        return 1 - NEWS_START, NEWS_START
    credit = lambda rec: max(0.1, 0.5 + ((rec["hit_pct"] or 50) - (rec["base_pct"] or 50)) / 20)  # noqa: E731
    t, n = credit(tech), credit(news_rec)
    return round(t / (t + n), 2), round(n / (t + n), 2)


def words(lean: str, zh: bool) -> str:
    return {"up": ("偏强", "leaning higher"), "down": ("偏弱", "leaning lower"), "flat": ("方向不明", "no clear lean")}[lean][0 if zh else 1]


async def view(runtime, instrument: market.Instrument, lang: str, *, allow_model: bool = True) -> dict:
    zh = lang == "zh"
    settings = runtime.settings
    engine, get = runtime.engine, runtime.market_fetch
    bars = await asyncio.to_thread(history.bars, engine, get, instrument)
    tech = await asyncio.to_thread(technical.view, bars, lang)
    news_view = None
    if settings.desk_news_enabled and instrument.kind != "index":
        model = getattr(runtime.planner, "fast_model", None) or getattr(runtime.planner, "model", None)
        news_view = await news.view(get, instrument, bars, lang, runtime.gateway if allow_model else None, model)
        if not news_view["count"]:
            news_view = None
    backtest = tech.get("backtest") or {}
    with Session(engine) as session:
        rows = ledger(session, instrument.symbol)
        score_due(session, rows, bars)
        nrec = news_record(rows)
        w_t, w_n = weights(backtest, nrec, news_view is not None)
        # the technical agent's probability already starts from how often an ordinary 5 sessions ended higher;
        # the news agent moves it by at most ±6 points, times its weight
        tech_prob = tech["prob_up"]
        shift = news_view["prob_shift"] if news_view else 0.0
        prob = max(30.0, min(70.0, tech_prob + w_n * shift))
        lean = technical.lean_of(prob)
        if tech.get("day") and len(bars) > technical.WARMUP:
            record(session, instrument.symbol, tech["day"], prob, lean, tech["score"],
                   news_view["score"] if news_view else None, tech["close"])
        rows = ledger(session, instrument.symbol)
        ok = chain_ok(rows)
        live_scored = [r for r in rows if r.outcome_pct is not None]
        live_dir = [r for r in live_scored if r.right is not None]
        live = {"forecasts": len(rows), "scored": len(live_scored), "hits": sum(bool(r.right) for r in live_dir),
                "hit_pct": round(sum(bool(r.right) for r in live_dir) / len(live_dir) * 100) if live_dir else None,
                "chain_ok": ok}
        recent_live = [{"day": r.day, "lean": r.lean, "prob_pct": round(r.prob_up), "outcome_pct": r.outcome_pct, "right": r.right,
                        "kind": "live"} for r in reversed(rows[-8:])]
        # the agent team's own calls, in a chain of their own
        ai_rows = ledger(session, instrument.symbol + AI)
        score_due(session, ai_rows, bars)
        ai_dir = [r for r in ai_rows if r.right is not None]
        ai = {"forecasts": len(ai_rows), "scored": sum(r.outcome_pct is not None for r in ai_rows),
              "hits": sum(bool(r.right) for r in ai_dir),
              "hit_pct": round(sum(bool(r.right) for r in ai_dir) / len(ai_dir) * 100) if ai_dir else None,
              "chain_ok": chain_ok(ai_rows)}
        recent_ai = [{"day": r.day, "lean": r.lean, "prob_pct": round(r.prob_up), "outcome_pct": r.outcome_pct, "right": r.right,
                      "kind": "ai"} for r in reversed(ai_rows[-8:])]
    tech_lean, news_l = tech["lean"], (news_view["lean"] if news_view else None)
    agree = None if news_l is None or "flat" in (tech_lean, news_l) else tech_lean == news_l
    gap = abs(prob - 50)
    confidence = "low" if gap < 3 or agree is False else "medium" if gap < 6 else "high"
    ma20 = next((s["state"] for s in tech["signals"] if s["name"] == "MA20"), None)
    n_articles = news_view["count"] if news_view else 0
    if zh:
        summary = (f"技术面{words(tech_lean, zh)}（上涨概率 {tech_prob:.0f}%）"
                   + (f"，消息面{words(news_l, zh)}（{n_articles} 篇报道，得分 {news_view['score']:+d}）" if news_view else "，消息面暂无足够报道")
                   + f"。按权重 {w_t:.2f} / {w_n:.2f} 合成，未来 {technical.HORIZON} 个交易日上涨概率 {prob:.0f}%，整体{words(lean, zh)}。")
    else:
        summary = (f"Technicals are {words(tech_lean, zh)} ({tech_prob:.0f}% chance higher)"
                   + (f", the news is {words(news_l, zh)} ({n_articles} stories, score {news_view['score']:+d})" if news_view else ", too little news to read")
                   + f". Weighted {w_t:.2f} / {w_n:.2f}, the chance of a higher close in {technical.HORIZON} sessions is {prob:.0f}%: "
                   f"{words(lean, zh)}.")
    change = []
    if ma20:
        change.append(("收盘价相对 MA20 的位置改变（当前：" + ma20 + "）") if zh else f"The close crossing MA20 (now: {ma20})")
    if news_view:
        change.append({"down": ("独立财经媒体与券商的报道转向正面", "The independent press and brokers turning positive"),
                       "up": ("独立财经媒体的报道转向负面", "The independent press turning negative"),
                       "flat": ("出现方向明确的重大消息（财报、监管、诉讼）", "A clear-cut piece of news (earnings, regulation, a lawsuit)")}[news_l][0 if zh else 1])
    risks = [("5 个交易日内若有财报或重大事件，历史规律可能失效。" if zh else "Earnings or a major event inside the 5 sessions can break past patterns.")]
    if backtest.get("hit_pct") is not None and backtest.get("base_pct") is not None and backtest["hit_pct"] <= backtest["base_pct"]:
        risks.append(f"技术面在这只股票上的回测命中率 {backtest['hit_pct']}%，没有跑赢“一直猜涨”的 {backtest['base_pct']}%。" if zh else
                     f"On this stock the technical agent's backtest is right {backtest['hit_pct']}% of the time, no better than "
                     f"always guessing 'up' ({backtest['base_pct']}%).")
    if news_view and nrec["forecasts"] < NEWS_TRUSTED:
        risks.append(f"消息面智能体的实盘记录刚开始（{nrec['forecasts']} 次已评分），权重暂定为 {NEWS_START}。" if zh else
                     f"The news agent's live record has just started ({nrec['forecasts']} scored); its weight is fixed at {NEWS_START} for now.")
    recent_bt = [c | {"kind": "backtest"} for c in reversed((backtest.get("calls") or [])[-8:])]

    def keep_ai_call(payload: dict) -> None:
        lean_ai = (payload.get("overseer") or {}).get("lean")
        if lean_ai in ("up", "down", "flat") and tech.get("day"):
            with Session(engine) as s2:
                record(s2, instrument.symbol + AI, tech["day"], prob, lean_ai, tech["score"],
                       news_view["score"] if news_view else None, tech["close"])

    # Exporting a report reuses the existing team's result; it must not start or retry paid work.
    team = (agents.ensure(runtime, instrument, lang, tech, news_view, backtest, on_done=keep_ai_call)
            if allow_model else agents.current(engine, instrument.symbol, tech.get("day") or "", lang))
    with Session(engine) as session:
        q = market.quote(session, instrument)
    return {
        "symbol": instrument.symbol, "name": instrument.name if zh else instrument.name_en, "horizon_days": technical.HORIZON,
        "as_of": market.time_text(q["at"], q["market"], lang) if q else (tech.get("day") or ""), "sample": False,
        "bars": tech.get("bars", len(bars)), "since": bars[0][0] if bars else None,
        "overseer": {"lean": lean, "prob_up_pct": round(prob), "confidence": confidence, "agree": agree, "summary": summary,
                     "change_view": change, "risks": risks},
        "technical": {"lean": tech_lean, "score": tech["score"], "prob_up": tech_prob, "hit_pct": backtest.get("hit_pct"),
                      "forecasts": backtest.get("forecasts") or 0, "base_pct": backtest.get("base_pct"), "weight": w_t,
                      "signals": tech["signals"]},
        "news": None if news_view is None else {
            "lean": news_l, "score": news_view["score"], "hit_pct": nrec["hit_pct"], "forecasts": nrec["forecasts"],
            "base_pct": nrec["base_pct"], "weight": w_n, "camps": news_view["camps"], "articles": news_view["articles"],
            "priced_in": news_view["priced_in"], "sources": news_view["sources"], "labelled_by": news_view["labelled_by"],
            "count": n_articles},
        "record": {"hit_pct": backtest.get("hit_pct"), "forecasts": backtest.get("forecasts") or 0, "base_pct": backtest.get("base_pct"),
                   "since": backtest.get("since"), "recent": recent_ai + recent_live + recent_bt, "live": live, "ai": ai},
        "agents": agents.public(team, runtime),
        "research": research.public(research.current(engine, instrument.symbol, lang), settings),
    }

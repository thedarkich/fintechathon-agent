"""The skill for WeChat's own AI (小程序 AI 开发模式, miniprogram/agent/foxyBank): the atomic interfaces it calls.

WeChat's AI picks an interface and fills its arguments; the interface calls these routes with the Mini Program's own
token. The same rule as everywhere: their AI plans, our code decides. Reads return masked data; a transfer becomes a
plan checked by the bank's rules and waiting for the yes in the bank app, never a payment. The Mini Program's own pages
(the ones WeChat's cards open) read through the same routes.
"""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app import charts, clock, market
from app.agent import audit, locks, service
from app.agent.actions import REGISTRY
from app.agent.core import Ctx, Refuse
from app.api.accounts import throttle
from app.api.miniprogram import CHANNEL, SKILL, channel_link, skill_trace
from app.api.security import problem
from app.api.views import plan_view
from app.bank import analysis, categories, transfers
from app.channels import wechat
from app.models import BankAccount, Payee, UserAccount

router = APIRouter(prefix="/api/channels/miniprogram/skill")

# Each entry is an explicit, read-only bank action. Confirmations use the bank app.
SECTIONS = {
    'holdings': 'wealth_holdings', 'shares': 'stock_positions', 'funds': 'fund_list', 'monthly': 'invest_plans',
    'gold': 'gold_quote', 'savings': 'savings_products', 'deposits': 'deposits_list', 'markets': 'market_quote',
    'cards': 'cards', 'history': 'transactions', 'alerts': 'notifications',
}


@router.get('/sections/{section}')
def section_view(request: Request, section: str, lang: Literal['zh', 'en'] = 'zh', symbol: str = 'NVDA'):
    with Session(request.app.state.runtime.engine) as session:
        user = skill_call(request, session, 'section:' + section[:24], lang)
        if section not in SECTIONS:
            raise problem(404, 'Unknown service.', '没有这个服务。', 'UNKNOWN_SECTION')
        action = REGISTRY[SECTIONS[section]]
        if action.rule != 'G_QUERY':
            raise problem(403, 'Use the bank app for this operation.', '请在银行 App 中办理。', 'APP_REQUIRED')
        ctx = Ctx(session=session, user=user, now=clock.now(session, user.id), lang=lang)
        response = {}
        args = {}
        if section == 'markets':
            response['symbols'] = [{'code': s.symbol, 'name': s.name if lang == 'zh' else s.name_en,
                                    'detail': ('/fund/' if s.manager else '/stock/') + s.symbol if s.kind != 'index' else ''}
                                   for s in market.CATALOGUE]
            if symbol not in market.BY_SYMBOL:
                raise problem(404, 'Unknown instrument.', '没有这个标的。', 'UNKNOWN_SYMBOL')
            args = {'symbols': [symbol]}
        try:
            resolved = action.resolve(ctx, action.args.model_validate(args))
            result = action.run(ctx, resolved)
            card = action.card(ctx, resolved, result) if action.card else None
            chart = charts.for_card(card, lang)
            response.update(chart=wechat.masked(chart) if chart else None,
                            text='' if chart else wechat.mask(action.reply(ctx, resolved, result)))
        except Refuse as exc:
            response['text'] = exc.zh if lang == 'zh' else exc.en
        session.commit()
        return response


class SkillTransferIn(BaseModel):
    payee_id: str = Field(min_length=1, max_length=64)
    amount_yuan: float = Field(gt=0, le=1_000_000)
    memo: str | None = Field(default=None, max_length=40)
    lang: Literal["zh", "en"] = "zh"


def yuan(fen: int) -> float:
    return round(fen / 100, 2)


def skill_call(request: Request, session: Session, interface: str, lang: str) -> UserAccount:
    """Who is asking (the link's customer), within the skill's own rate limit; every call is audited. Under a safety
    lock the skill stops, as the chat channels do: another AI acting for the customer is exactly what a lock pauses."""
    row = channel_link(request, session)
    throttle(request, [("mp-skill", row.id, 60, 30)])
    user = session.get(UserAccount, row.user_id)
    # the Mini Program's own pages (the ones WeChat's cards open) read the same data; the log says which one asked
    by = CHANNEL if request.headers.get("x-mp-page") == "1" else SKILL
    audit.append(session, user.id, "skill_call", {"interface": interface, "lang": lang, "channel": by,
                                                  **({"trace": t} if (t := skill_trace(request)) else {})})
    if any(lock.scope in ("red", "agent") for lock in locks.active(session, user.id)):
        session.commit()
        raise problem(423, "The safety lock is on: the assistant is paused until the customer lifts it in the bank app.",
                      "安全锁已开启：助手暂停，客户在银行 App 里解除后才能继续。", "LOCKED")
    return user


@router.get("/accounts")
async def skill_accounts(request: Request, lang: Literal["zh", "en"] = "zh"):
    """getAccountSummary: each account's balance (number cut to its last four) and this month's spending and income."""
    with Session(request.app.state.runtime.engine) as session:
        user = skill_call(request, session, "getAccountSummary", lang)
        today = clock.now(session, user.id).date()
        accounts = session.exec(select(BankAccount).where(BankAccount.user_id == user.id, BankAccount.status == "open")
                                .order_by(BankAccount.created_at)).all()
        month = analysis.spending(session, user.id, *analysis.period_bounds("month", today, 0))
        session.commit()
        return {"as_of": today.isoformat(),
                "accounts": [{"kind": a.kind, "name": a.name if lang == "zh" else a.name_en, "tail": a.number[-4:],
                              "balance_yuan": yuan(a.balance_fen)} for a in accounts],
                "cash_yuan": yuan(sum(a.balance_fen for a in accounts)),
                "month_spend_yuan": yuan(month["spend_fen"]), "month_income_yuan": yuan(month["income_fen"])}


@router.get("/spending")
async def skill_spending(request: Request, period: Literal["month", "year"] = "month", offset: int = 0,
                         lang: Literal["zh", "en"] = "zh"):
    """getSpendingReport: what a month or year cost, by category, against the period before."""
    if not -24 <= offset <= 0:
        raise problem(422, "offset is 0 for the current period, -1 for the one before, down to -24.",
                      "offset 取 0（本期）到 -24（往前 24 期）。", "BAD_OFFSET")
    with Session(request.app.state.runtime.engine) as session:
        user = skill_call(request, session, "getSpendingReport", lang)
        report = analysis.report(session, user.id, clock.now(session, user.id).date(), period, offset)
        session.commit()
        rows = sorted(report["changes"], key=lambda c: -c["fen"])[:8]
        return {"period": period, "start": report["start"], "end": report["end"], "complete": report["complete"],
                "spend_yuan": yuan(report["spend_fen"]), "income_yuan": yuan(report["income_fen"]),
                "previous_spend_yuan": yuan(report["previous_spend_fen"]),
                "categories": [{"category": categories.label(c["category"], lang), "spend_yuan": yuan(c["fen"]),
                                "previous_yuan": yuan(c["previous_fen"])} for c in rows]}


@router.get("/payees")
async def skill_payees(request: Request, lang: Literal["zh", "en"] = "zh"):
    """listPayees: saved payees with the ids prepareTransfer takes. Account numbers are cut to their last four."""
    with Session(request.app.state.runtime.engine) as session:
        user = skill_call(request, session, "listPayees", lang)
        rows = session.exec(select(Payee).where(Payee.user_id == user.id).order_by(Payee.created_at)).all()
        session.commit()
        zh = lang == "zh"
        return {"payees": [{"payee_id": p.id, "name": p.name if zh else (p.name_en or p.name),
                            "note": p.note if zh else transfers.note_en(p.note),
                            "bank": p.bank if zh else transfers.bank_en(p.bank), "account_tail": p.account_no[-4:]}
                           for p in rows]}


@router.post("/transfer")
async def skill_transfer(request: Request, body: SkillTransferIn):
    """prepareTransfer: a transfer to a saved payee, planned and checked, waiting for the yes in the bank app."""
    runtime = request.app.state.runtime
    with Session(runtime.engine) as session:
        user = skill_call(request, session, "prepareTransfer", body.lang)
        payee = session.get(Payee, body.payee_id)
        if payee is None or payee.user_id != user.id:  # an id from somewhere else, or made up
            session.commit()
            raise problem(404, "No saved payee has that id. Look the payee up with listPayees first.",
                          "收款人列表里没有这个 id，请先用 listPayees 查找收款人。", "PAYEE_NOT_FOUND")
        # the id, not the name: two payees can share a name, and the plan must hold the one the AI looked up
        args = {"payee": payee.id, "amount_yuan": body.amount_yuan, **({"memo": body.memo} if body.memo else {})}
        try:
            plan = service.screen_plan(session, user, "transfer", args, lang=body.lang, channel=SKILL,
                                       trace=skill_trace(request))
        except service.ScreenError as exc:
            raise problem(422, "Those details can't be used.", "这些信息无法使用。", exc.errors[0].split(":")[0]) from None
        view = plan_view(plan, Ctx(session=session, user=user, now=clock.now(session, user.id), lang=body.lang, plan=plan))
        step = view["steps"][0]
        base = (runtime.settings.wecom_app_url or runtime.settings.public_base_url).rstrip("/")
        zh = body.lang == "zh"
        waiting = plan.status == "awaiting_approval"
        return {"plan_id": plan.id, "status": plan.status, "tier": plan.tier, "waiting_for_confirmation": waiting,
                "summary": wechat.mask(step["text"]), "amount_yuan": yuan(step["fen"]) if step["fen"] else body.amount_yuan,
                "payee": payee.name if zh else (payee.name_en or payee.name), "account_tail": payee.account_no[-4:],
                "needs": (("交易密码 + 短信验证码" if zh else "your PIN and an SMS code") if plan.tier == "red"
                          else ("在 App 里点确认" if zh else "a tap to confirm in the app")) if waiting else None,
                "error": step["error"], "confirm_url": f"{base}/#/confirm/{plan.id}" if waiting else None}

"""Limits the customer sets on the assistant itself: a daily cap on what it may pay for them, and paying only payees
saved at least a day. Tighter than the bank's own rules, never looser: the bank's rules still apply on top.

The same shape as the controls payment networks and platforms put on AI agents (11 November): Visa's and Mastercard's agent
payments let the customer set spending rules, WeChat's AI quota caps an agent's money, and JD's A2P2 bounds each level by
an amount, the payees allowed and a time window. As with a card's limit, tightening is a tap (and works under a safety
lock, as stopping a loss should) and loosening needs the PIN and a code.
"""

from pydantic import Field

from app import clock
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.models import AssistantLimit
from app.money import yuan


class LimitsArgs(Args):
    daily_yuan: float | None = Field(default=None, ge=0, le=50_000)  # 0 removes the customer's own cap
    known_payees_only: bool | None = None


def cap(fen: int | None, zh: bool) -> str:
    return ("不限（只按银行规则）" if zh else "none (the bank's rules only)") if fen is None else yuan(fen)


def switch(on: bool, zh: bool) -> str:
    return ("开" if on else "关") if zh else ("on" if on else "off")


def limits_resolve(ctx: Ctx, args: LimitsArgs) -> dict:
    if args.daily_yuan is None and args.known_payees_only is None:
        raise Ask("daily_yuan", "想让小狐每天最多帮你付多少？", "How much may I pay for you a day, at most?")
    row = ctx.session.get(AssistantLimit, ctx.user.id)
    old_fen, old_known = (row.daily_fen, row.known_payees_only) if row else (None, False)
    fen = old_fen if args.daily_yuan is None else (None if args.daily_yuan == 0 else round(args.daily_yuan * 100))
    known = old_known if args.known_payees_only is None else args.known_payees_only
    if fen == old_fen and known == old_known:
        raise Refuse("NO_CHANGE", "已经是这个设置了。", "That's already the setting.")
    looser = (old_fen is not None and (fen is None or fen > old_fen)) or (old_known and not known)
    return {"old_fen": old_fen, "fen": fen, "old_known": old_known, "known": known, "looser": looser}


def limits_describe(ctx: Ctx, r: dict) -> str:
    zh = ctx.lang == "zh"
    parts = []
    if r["fen"] != r["old_fen"]:
        parts.append(ctx.t(f"小狐每天最多帮你付：{cap(r['old_fen'], zh)} → {cap(r['fen'], zh)}",
                           f"Most I may pay for you a day: {cap(r['old_fen'], zh)} → {cap(r['fen'], zh)}"))
    if r["known"] != r["old_known"]:
        parts.append(ctx.t(f"只付给保存满一天的收款人：{switch(r['old_known'], zh)} → {switch(r['known'], zh)}",
                           f"Pay only payees saved at least a day: {switch(r['old_known'], zh)} → {switch(r['known'], zh)}"))
    return "；".join(parts) if zh else "; ".join(parts)


def limits_run(ctx: Ctx, r: dict) -> dict:
    row = ctx.session.get(AssistantLimit, ctx.user.id) or AssistantLimit(user_id=ctx.user.id)
    row.daily_fen, row.known_payees_only, row.updated_at = r["fen"], r["known"], clock.iso(ctx.now)
    ctx.session.add(row)
    return {"daily_fen": r["fen"], "known_payees_only": r["known"]}


def limits_compensate(ctx: Ctx, r: dict, res: dict) -> None:
    row = ctx.session.get(AssistantLimit, ctx.user.id)
    if row:
        row.daily_fen, row.known_payees_only = r["old_fen"], r["old_known"]
        ctx.session.add(row)


register(Action(
    name="assistant_limits", args=LimitsArgs,
    help="Limits the customer sets on the assistant itself, tighter than the bank's own: daily_yuan = the most it may pay "
         "for them in a day (0 removes their cap); known_payees_only = pay only payees saved at least a day. "
         "Not the bank's transfer limits, which can't be changed.",
    resolve=limits_resolve, run=limits_run, compensate=limits_compensate, describe=limits_describe,
    reply=lambda ctx, r, res: ctx.t(f"已设好：{limits_describe(ctx, r)}。银行自己的规则照常适用。",
                                    f"Done: {limits_describe(ctx, r)}. The bank's own rules still apply."),
    rule=lambda ctx, r: "R_LIMIT_LOOSER" if r["looser"] else "Y_LIMIT_TIGHTER",
    examples=["小狐每天最多帮我付500", "只能给保存过的收款人转账", "cap what you can pay for me at 300 a day"],
))

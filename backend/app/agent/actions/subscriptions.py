"""Recurring charges and direct debits. The brief lists subscription queries as yellow, so they are."""

from pydantic import Field

from app import clock
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.agent.resolve import find_subscription
from app.bank import analysis
from app.bank.categories import label
from app.models import Subscription
from app.money import yuan


def subscriptions_run(ctx: Ctx, r: dict) -> dict:
    subs = analysis.refresh_subscriptions(ctx.session, ctx.user.id, ctx.today)
    trials = set(analysis.new_trials(subs, ctx.today))
    return {
        "items": [{"id": s.id, "merchant": s.merchant, "fen": s.amount_fen, "cycle": s.cycle, "status": s.status,
                   "next_charge_on": s.next_charge_on, "category": s.category, "new": s.id in trials,
                   "remind_days_before": s.remind_days_before, "charges": s.charges}
                  for s in subs],
        "overlaps": analysis.overlaps(subs),
        "monthly_fen": analysis.monthly_cost(subs),
    }


def subscriptions_reply(ctx: Ctx, r: dict, res: dict) -> str:
    active = [s for s in res["items"] if s["status"] == "active"]
    if not active:
        return ctx.t("没有发现正在扣费的订阅。", "No active recurring charges found.")
    cycle = {"monthly": ctx.t("每月", "monthly"), "yearly": ctx.t("每年", "yearly")}
    lines = [ctx.t(f"发现 {len(active)} 项自动扣费，约合每月 {yuan(res['monthly_fen'])}：",
                   f"{len(active)} recurring charges, about {yuan(res['monthly_fen'])} a month:")]
    for s in active:
        lines.append(f"· {s['merchant']} {yuan(s['fen'])} {cycle[s['cycle']]}" + ctx.t(f"，下次 {s['next_charge_on']}", f", next {s['next_charge_on']}")
                     + (ctx.t("（近期新开通）", " (started recently)") if s["new"] else ""))
    for group in res["overlaps"]:
        kind = ctx.t("音乐" if group["group"] == "music" else "视频", "music" if group["group"] == "music" else "video")
        names = "、".join(group["merchants"]) if ctx.lang == "zh" else ", ".join(group["merchants"])
        lines.append(ctx.t(f"提示：您同时订阅了 {len(group['merchants'])} 个{kind}会员（{names}），可以考虑取消一个。",
                           f"Tip: you pay for {len(group['merchants'])} {kind} services ({names}); you might cancel one."))
    return "\n".join(lines)


register(Action(
    name="subscriptions", args=Args,
    help="List recurring charges / direct debits found in transactions, with overlaps (paying twice) and recently started ones.",
    resolve=lambda ctx, a: {}, run=subscriptions_run,
    describe=lambda ctx, r: ctx.t("查看自动扣费与订阅（涉及扣款授权，按规则需确认）", "Show subscriptions and direct debits (debit authorisations, so this needs confirmation)"),
    reply=subscriptions_reply, rule="Y_SUBSCRIPTION",
    card=lambda ctx, r, res: {"type": "subscriptions", **res},
    examples=["我有哪些自动续费", "what subscriptions am I paying for"],
))


def review_run(ctx: Ctx, r: dict) -> dict:
    """Which recurring charges the customer may not need, each with the reason found in their own records. Nothing
    is cancelled here: the customer picks, and the cancellations go on one card of their own."""
    subs = [s for s in analysis.refresh_subscriptions(ctx.session, ctx.user.id, ctx.today) if s.status == "active"]
    trials = set(analysis.new_trials(subs, ctx.today))
    monthly = {s.id: s.amount_fen if s.cycle == "monthly" else round(s.amount_fen / 12) for s in subs}
    reasons: dict[str, list[dict]] = {s.id: [] for s in subs}
    for group in analysis.overlaps(subs):
        members = [s for s in subs if s.id in group["ids"]]
        keep = min(members, key=lambda s: clock.to_date(s.first_seen))  # the one they have had longest
        for s in members:
            if s.id != keep.id:
                reasons[s.id].append({"code": "DUPLICATE", "with": keep.merchant, "group": group["group"]})
    for s in subs:
        if s.id in trials:
            reasons[s.id].append({"code": "NEW", "since": s.first_seen[:10]})
        days = (clock.to_date(s.next_charge_on) - ctx.today).days
        if s.cycle == "yearly" and 0 <= days <= 30:
            reasons[s.id].append({"code": "YEARLY_SOON", "days": days})
    if subs:
        top = max(subs, key=lambda s: monthly[s.id])
        if monthly[top.id] >= 10_000 and not reasons[top.id]:  # ¥100 a month or more
            reasons[top.id].append({"code": "BIGGEST", "monthly_fen": monthly[top.id]})
    items = [{"id": s.id, "merchant": s.merchant, "fen": s.amount_fen, "cycle": s.cycle, "next_charge_on": s.next_charge_on,
              "monthly_fen": monthly[s.id], "reasons": reasons[s.id], "suggested": bool(reasons[s.id])} for s in subs]
    items.sort(key=lambda i: (not i["suggested"], -i["monthly_fen"]))
    return {"items": items, "saving_fen": sum(i["monthly_fen"] for i in items if i["suggested"]),
            "monthly_fen": analysis.monthly_cost(subs)}


def reason_text(ctx: Ctx, reason: dict) -> str:
    code = reason["code"]
    if code == "DUPLICATE":
        kind = ctx.t("音乐" if reason["group"] == "music" else "视频", "music" if reason["group"] == "music" else "video")
        return ctx.t(f"和{reason['with']}重复，都是{kind}会员", f"overlaps with {reason['with']} (both {kind})")
    if code == "NEW":
        return ctx.t(f"{reason['since']} 才开始扣费，可能是试用到期后自动续费", f"charging only since {reason['since']}: maybe a trial that rolled over")
    if code == "YEARLY_SOON":
        return ctx.t(f"年费，{reason['days']} 天后扣款", f"a yearly fee, charged in {reason['days']} days")
    return ctx.t(f"所有订阅里最贵的一项，约合每月 {yuan(reason['monthly_fen'])}", f"your most expensive one, about {yuan(reason['monthly_fen'])} a month")


def review_reply(ctx: Ctx, r: dict, res: dict) -> str:
    picked = [i for i in res["items"] if i["suggested"]]
    if not res["items"]:
        return ctx.t("没有发现正在扣费的订阅。", "No active recurring charges found.")
    if not picked:
        return ctx.t(f"{len(res['items'])} 项订阅都没有发现重复、试用续费或临近的年费，暂时不用动。",
                     f"None of your {len(res['items'])} subscriptions overlaps, rolled over from a trial or has a yearly fee due: nothing to cut for now.")
    lines = [ctx.t(f"这 {len(picked)} 项可能用不上，都取消的话每月约省 {yuan(res['saving_fen'])}：",
                   f"{len(picked)} you may not need; cancelling them all saves about {yuan(res['saving_fen'])} a month:")]
    for i in picked:
        why = ctx.t("；", "; ").join(reason_text(ctx, x) for x in i["reasons"])
        lines.append(ctx.t(f"· {i['merchant']} {yuan(i['fen'])}：{why}", f"· {i['merchant']} {yuan(i['fen'])}: {why}"))
    names = "、".join(i["merchant"] for i in picked) if ctx.lang == "zh" else ", ".join(i["merchant"] for i in picked)
    lines.append(ctx.t(f"在卡片上勾选要取消的，一次确认即可；也可以直接说“取消订阅：{names}”。",
                       f"Tick the ones to cancel and confirm them together, or say “cancel these subscriptions: {names}”."))
    return "\n".join(lines)


register(Action(
    name="subscription_review", args=Args,
    help="Which subscriptions the customer may not need, each with the bank's reason (overlapping services, a trial that "
         "rolled over, a yearly fee due soon, the most expensive one): '帮我把用不上的会员都退了', '帮我减少不用的开销'. "
         "Cancels nothing; the customer then picks.",
    resolve=lambda ctx, a: {}, run=review_run,
    describe=lambda ctx, r: ctx.t("看看哪些订阅可能用不上（涉及扣款授权，按规则需确认）",
                                  "Review which subscriptions you may not need (debit authorisations, so this needs confirmation)"),
    reply=review_reply, rule="Y_SUBSCRIPTION",
    card=lambda ctx, r, res: {"type": "subscription_review", **res},
    examples=["帮我把用不上的会员都退了", "which subscriptions can I cut"],
))


class SubArgs(Args):
    merchant: str | None = Field(default=None, max_length=40)


def pick(ctx: Ctx, text: str | None) -> Subscription:
    found = find_subscription(ctx.session, ctx.user.id, text or "")
    if not text and found.value is None:
        found.options = list(analysis.refresh_subscriptions(ctx.session, ctx.user.id, ctx.today))
        found.options = [s for s in found.options if s.status == "active"]
        if len(found.options) == 1:
            return found.options[0]
    if found.ambiguous:
        raise Ask("merchant", "是哪一项订阅？", "Which subscription?",
                  [{"value": s.merchant, "label_zh": f"{s.merchant} {yuan(s.amount_fen)}", "label_en": f"{s.merchant} {yuan(s.amount_fen)}"}
                   for s in found.options])
    if found.value is None:
        if not text:
            raise Refuse("SUB_NOT_FOUND", "没有正在扣费的订阅。", "There are no active subscriptions.")
        raise Refuse("SUB_NOT_FOUND", f"没有找到正在扣费的“{text}”。", f"No active subscription matches “{text}”.")
    return found.value


def sub_fields(s: Subscription) -> dict:
    return {"subscription_id": s.id, "merchant": s.merchant, "fen": s.amount_fen, "cycle": s.cycle,
            "next_charge_on": s.next_charge_on, "category": s.category, "remind": s.remind_days_before}


# What stopping the bank's side leaves for the customer to do. The bank can stop a merchant charging this account; it
# cannot end a membership the merchant renews on its own side, and a bill paid automatically now has to be paid by hand.
MEMBERSHIP = ("digital", "entertainment", "health")


def after_cancel(r: dict) -> tuple[str, str]:
    m = r["merchant"]
    if r["category"] == "utilities":
        return ("以后这笔费用要你自己缴，记得按时交，以免欠费停用。",
                "From now on you pay this bill yourself: pay it on time so the service isn't cut off.")
    if r["category"] in MEMBERSHIP:
        return (f"这只停了从你卡里的扣款：{m} 那边的会员如果开着自动续费，请在 {m} 的 App 里关掉；"
                "如果是在手机应用商店订阅的，要到应用商店的订阅管理里取消。",
                f"This stops the charge to your account only: if {m} renews the membership itself, turn auto-renew off "
                f"in the {m} app, or in your phone's app store subscriptions if you subscribed there.")
    return (f"如果 {m} 那边还有你签的自动续费协议，也请在 {m} 那里取消。",
            f"If you also signed up to auto-renew with {m}, cancel that with them too.")


def cancel_run(ctx: Ctx, r: dict) -> dict:
    sub = ctx.session.get(Subscription, r["subscription_id"])
    sub.status, sub.cancelled_at = "cancelled", clock.iso(ctx.now)
    ctx.session.add(sub)
    return {"cancelled": True, "next_charge_on": r["next_charge_on"]}


register(Action(
    name="subscription_cancel", args=SubArgs, help="Cancel a recurring charge / direct debit by merchant name or kind (music, video); without one the bank asks which.",
    resolve=lambda ctx, a: sub_fields(pick(ctx, a.merchant)), run=cancel_run,
    describe=lambda ctx, r: ctx.t(f"取消 {r['merchant']} 的自动扣费（{yuan(r['fen'])}，{label(r['category'], 'zh')}），{r['next_charge_on']} 起不再扣款",
                                  f"Cancel the {r['merchant']} recurring charge ({yuan(r['fen'])}); no charge from {r['next_charge_on']}"),
    reply=lambda ctx, r, res: ctx.t(f"已停止 {r['merchant']} 从你卡里自动扣费，{r['next_charge_on']} 不会再扣款。"
                                    + after_cancel(r)[0],
                                    f"Stopped {r['merchant']} charging your account: there will be no charge on "
                                    f"{r['next_charge_on']}. " + after_cancel(r)[1]),
    rule="Y_SUBSCRIPTION",
    examples=["取消爱奇艺会员", "cancel my QQ music"],
))


class RemindArgs(Args):
    merchant: str | None = Field(default=None, max_length=40)
    days_before: int = Field(default=3, ge=1, le=30)


def remind_run(ctx: Ctx, r: dict) -> dict:
    sub = ctx.session.get(Subscription, r["subscription_id"])
    sub.remind_days_before = r["days_before"]
    ctx.session.add(sub)
    return {"days_before": r["days_before"]}


def remind_reply(ctx: Ctx, r: dict, res: dict) -> str:
    from datetime import date

    days, due = r["days_before"], r["next_charge_on"]
    if (date.fromisoformat(due) - ctx.today).days < days:  # this charge is too close to be reminded about
        return ctx.t(f"好的，{r['merchant']} 每次续费前 {days} 天会提醒您。这次扣费（{due}）已不足 {days} 天，从下一次续费开始提醒。",
                     f"Done: I'll remind you {days} days before {r['merchant']} renews. The next charge ({due}) is less than "
                     f"{days} days away, so the reminders start with the one after.")
    return ctx.t(f"好的，{r['merchant']} 续费前 {days} 天会提醒您（下次扣费 {due}）。",
                 f"Done: I'll remind you {days} days before {r['merchant']} renews (next charge {due}).")


def remind_compensate(ctx: Ctx, r: dict, res: dict) -> dict:
    sub = ctx.session.get(Subscription, r["subscription_id"])
    sub.remind_days_before = r["remind"]
    ctx.session.add(sub)
    return {"restored": True}


register(Action(
    name="subscription_remind", args=RemindArgs, help="Remind before a subscription renews. merchant (or kind, or none to be asked), days_before 1-30.",
    resolve=lambda ctx, a: {**sub_fields(pick(ctx, a.merchant)), "days_before": a.days_before}, run=remind_run,
    describe=lambda ctx, r: ctx.t(f"{r['merchant']} 续费前 {r['days_before']} 天提醒我", f"Remind me {r['days_before']} days before {r['merchant']} renews"),
    reply=remind_reply, rule="Y_SUBSCRIPTION", compensate=remind_compensate,
))

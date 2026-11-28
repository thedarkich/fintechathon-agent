"""Explicit public projections. Nothing internal (hashes, raw secrets, other customers) leaves here."""

from app import charts
from app.agent import executor
from app.agent.actions import REGISTRY
from app.agent.core import Ctx
from app.agent.policy import PURPOSES, explain, explain_signal, purpose_options
from app.bank import transfers
from app.models import Message, Plan
from app.money import capitals, yuan

# answers the website draws from the bank's chart (app/charts.py); report and spending have their own charts there
WEB_CHARTS = {"balances", "safe_to_spend", "holdings", "compare", "subscriptions", "analysis", "market", "stock_positions",
              "market_analysis", "gold", "wallet_insight"}


def with_chart(card: dict, lang: str) -> dict:
    if card.get("type") in WEB_CHARTS and (built := charts.for_card(card, lang)) is not None:
        return {**card, "chart": built, **({"details_chart": charts.market_analysis_details(card, lang)} if card.get("type") == "market_analysis" else {})}
    return card


def message_view(m: Message) -> dict:
    return {"id": m.id, "at": m.at, "role": m.role, "text": m.text, "lang": m.lang, "plan_id": m.plan_id,
            "cards": [with_chart(c, m.lang or "zh") for c in m.cards or []]}


def details(ctx: Ctx, action: str, r: dict | None) -> list[dict]:
    """The facts a customer checks before saying yes, as label and value pairs (the confirmation card).
    Actions not listed here are shown by their one-line description instead."""
    if not r:
        return []
    zh = ctx.lang == "zh"

    def row(label_zh: str, label_en: str, value: str) -> dict:
        return {"label": label_zh if zh else label_en, "value": value}

    if action in ("transfer", "schedule_transfer", "phone_transfer"):
        who = r["payee"] if zh else r["payee_en"]
        note = r.get("payee_note") if zh else r.get("payee_note_en")
        if note:
            who += f"（{note}）" if zh else f" ({note})"
        bank = r["bank"] if zh else transfers.bank_en(r["bank"])
        rows = [row("收款人", "To", who)]
        if r.get("phone_masked"):
            rows.append(row("手机号", "Phone", r["phone_masked"]))
        rows += [row("收款账户", "Account", f"{bank} ****{r['account_tail']}")]
        if r.get("name_check") == "mismatch":
            rows.append(row("户名核验", "Name check", f"不一致：这个账户的户名是 {r['holder_masked']}" if zh
                            else f"Doesn't match: the account is in the name of {r['holder_masked']}"))
        elif r.get("name_check") == "match":
            rows.append(row("户名核验", "Name check", "一致" if zh else "Matches the account holder"))
        same = ("（与上次房租相同）" if zh else " (same as the last rent)") if r.get("amount_basis") == "last_rent" else ""
        rows.append(row("金额", "Amount", yuan(r["fen"]) + same))
        if zh:  # as a Chinese bank slip prints it, so the figure can't be misread
            rows.append(row("大写", "In words", capitals(r["fen"])))
        if r.get("purpose") in PURPOSES:
            label_zh, label_en, warn_zh, warn_en = PURPOSES[r["purpose"]]
            rows += [row("用途", "For", label_zh if zh else label_en), row("风险提示", "Warning", warn_zh if zh else warn_en)]
        if r.get("first_time"):
            rows.append(row("提醒", "Note", "第一次转给 TA，请确认是本人" if zh else "Your first transfer to them: check it's the right person"))
        if action in ("transfer", "phone_transfer"):
            rows.append(row("付款账户", "From", r["source"] if zh else r["source_en"]))
            arrival = r.get("arrival", "instant")
            text = {"instant": ("实时到账", "Now"), "standard": ("2 小时后", "In 2 hours"),
                    "next_day": ("次日凌晨", "Early tomorrow")}[arrival][0 if zh else 1]
            if arrival != "instant":
                text += "，到账前可以撤销" if zh else "; you can cancel until then"
            rows.append(row("到账", "Arrives", text))
        else:
            when = r["run_at"][:16].replace("T", " ")
            if r.get("repeat") == "monthly":
                when += "，每月重复" if zh else ", every month"
            rows.append(row("时间", "When", when))
        if r.get("memo"):
            rows.append(row("备注", "Note", r["memo"]))
        return rows
    if action == "merchant_order":
        item = f"{r['item_name']}（{r['shop']}）" if zh else f"{r['item_name_en']} ({r['shop_en']})"
        rows = [row("商品", "Item", item),
                row("金额", "Amount", yuan(r["fen"])),
                row("用餐", "Dining on", r["deliver_on"]) if r.get("booking") else row("送达", "Delivered", r["deliver_on"])]
        if r.get("recipient"):
            rows.append(row("为谁庆生" if r.get("booking") else "收货人", "For", r["recipient"]["name"] if zh else r["recipient"]["name_en"]))
        rows.append(row("付款", "Paid from", r["pay_from_label"] if zh else r.get("pay_from_label_en", r["pay_from_label"])))
        if r.get("place"):
            if r["place"].get("address"):
                rows.append(row("店铺地址", "Shop address", r["place"]["address"]))
            rows.append(row("说明", "Note", "演示：订单不会发给店家，价格为参考价" if zh else "A demo: the shop isn't sent the order; the price is for reference"))
        return rows
    if action == "collect":
        names = ("、" if zh else ", ").join(p["name"] if zh else p["name_en"] for p in r["people"])
        return [row("向谁收款", "From", names), row("总额", "Total", yuan(r["total_fen"])),
                row("每人", "Each pays", yuan(r["share_fen"]))]
    if action == "reserve_create":
        rows = [row("名称", "Name", r["name"]), row("金额", "Amount", yuan(r["fen"]))]
        if r.get("release_on"):
            rows.append(row("没用完的钱", "Unused money", f"{r['release_on']} 后退回活期" if zh else f"returns after {r['release_on']}"))
        return rows
    if action in ("wealth_subscribe", "wealth_redeem"):
        rows = [row("产品", "Product", r["product"] if zh else r["product_en"]), row("金额", "Amount", yuan(r["fen"]))]
        if zh:
            rows.append(row("大写", "In words", capitals(r["fen"])))
        if r.get("arrives_on"):
            rows.append(row("到账", "Arrives", r["arrives_on"]))
        return rows
    if action == "subscription_cancel":
        return [row("取消", "Cancel", r["merchant"]), row("每期", "Each charge", yuan(r["fen"]))]
    if action == "scheduled_cancel":
        when = r["run_at"][:16].replace("T", " ")
        rows = [row("收款人", "To", r["payee"] if zh else r["payee_en"]), row("金额", "Amount", yuan(r["fen"])),
                row("原定时间", "Was due", when)]
        if r.get("repeat") == "monthly":
            rows.append(row("以后", "After that", "每月的也不再转" if zh else "no more monthly transfers"))
        return rows
    if action == "plan_cancel":
        rows = [row("计划", "Plan", f"“{r['request']}”"), row("不再执行", "Won't run", f"{r['waiting']} 步" if zh else f"{r['waiting']} step(s)")]
        if r.get("undo") and r.get("done"):
            rows.append(row("撤销", "Undone", f"已完成的 {r['done']} 步" if zh else f"{r['done']} finished step(s)"))
        return rows
    if action == "book_table":
        rows = [row("餐厅", "Restaurant", r["name"])]
        if r.get("address"):
            rows.append(row("地址", "Address", r["address"]))
        rows += [row("用餐时间", "When", f"{r['date']} {r['time']}"),
                 row("人数", "People", f"{r['party']} 位" if zh else str(r["party"])),
                 row("说明", "Note", "演示：订座记在银行里，不会发给餐厅" if zh else "A demo: the bank records it; the restaurant isn't told")]
        return rows
    if action == "cancel_booking":
        return [row("餐厅", "Restaurant", r["name"]), row("用餐时间", "When", f"{r['date']} {r['time']}"),
                row("人数", "People", f"{r['party']} 位" if zh else str(r["party"])), row("订座号", "Booking code", r["code"])]
    if action == "transfer_cancel":
        return [row("撤销给", "Transfer to", r["payee"] if zh else r["payee_en"]), row("金额", "Amount", yuan(r["fen"]))]
    return []


# steps that move money out of the current account (to someone else, into a reserve or an investment, to savings)
MONEY_OUT = ("transfer", "phone_transfer", "schedule_transfer", "merchant_order", "wealth_subscribe", "account_transfer",
             "reserve_create")


def scope(ctx: Ctx, plan: Plan) -> list[dict] | None:
    """What a yes to this card authorises, stated the way a payment mandate states it (JD's A2P2 and Google's AP2 both
    bound one by amount, who, when and how often): the customer sees the limits of their own approval. All of it is
    already enforced (the approval hash, the re-check before a scheduled step runs); this only says it."""
    if plan.status != "awaiting_approval":
        return None
    pending = [x for x in plan.steps if x.get("status") == "pending" and x["action"] in MONEY_OUT
               and (x.get("resolved") or {}).get("fen")]
    if not pending:
        return None
    zh = ctx.lang == "zh"

    def who(step: dict) -> str:
        r, action = step["resolved"], step["action"]
        if action in ("transfer", "phone_transfer", "schedule_transfer"):
            return r["payee"] if zh else r["payee_en"]
        if action == "wealth_subscribe":
            return r["product"] if zh else r["product_en"]
        if action == "account_transfer":
            return r["target"] if zh else r["target_en"]
        if action == "reserve_create":
            return f"预留“{r['name']}”" if zh else f"money set aside, “{r['name']}”"
        rows = details(ctx, action, r)
        return rows[0]["value"] if rows else action

    def run_time(step: dict) -> str | None:
        # a scheduled transfer's step only sets it up: the money moves at the time the transfer itself is due
        return step["resolved"].get("run_at") if step["action"] == "schedule_transfer" else step.get("run_at_resolved")

    def when(step: dict) -> str:
        at = run_time(step)
        return (at[5:16].replace("T", " ") if at else ("确认后立即" if zh else "right after you confirm"))

    monthly = any(x["action"] == "schedule_transfer" and x["resolved"].get("repeat") == "monthly" for x in pending)
    scheduled = any(run_time(x) for x in pending)

    def row(label_zh: str, label_en: str, value: str) -> dict:
        return {"label": label_zh if zh else label_en, "value": value}

    sep = "、" if zh else ", "
    rows = [row("最多动用", "Moves at most", yuan(sum(x["resolved"]["fen"] for x in pending))),
            row("对象", "To", sep.join(dict.fromkeys(who(x) for x in pending))),
            row("执行时间", "When", sep.join(dict.fromkeys(when(x) for x in pending))),
            row("次数", "How often", ("每月一次，直到你取消" if zh else "monthly, until you stop it") if monthly
                else ("只此一次" if zh else "once only")),
            row("何时作废", "Void if", (f"卡片上任何内容有变化（这次确认绑定在 {plan.approval_hash[:8]} 上）" if zh else
                                       f"anything on this card changes (this yes is bound to {plan.approval_hash[:8]})")
                if plan.approval_hash else ("卡片上任何内容有变化" if zh else "anything on this card changes"))]
    if scheduled:
        rows.append(row("执行前", "Before it runs", "按规则再检查一次，风险升高就再问你" if zh
                        else "checked by the rules again; if the risk went up, you're asked again"))
    return rows


def plan_view(plan: Plan, ctx: Ctx) -> dict:
    steps = []
    for s in plan.steps:
        action = REGISTRY.get(s["action"])
        resolved = s.get("resolved")
        text = action.describe(ctx, resolved) if action and resolved is not None else s["action"]
        if s.get("status") == "pending":  # before the yes, a later step says when it runs (after it, the card shows it)
            from app.agent.replies import with_time

            text = with_time(ctx, text, s.get("run_at_resolved"))
        error = s.get("error")
        steps.append({
            "id": s["id"], "action": s["action"], "status": s.get("status") or "new", "removed": bool(s.get("removed")), "tier": s.get("tier"),
            "rule": s.get("rule"), "rule_text": explain(s["rule"], ctx.lang) if s.get("rule") else None,
            "signals": [explain_signal(x, ctx.lang) for x in s.get("signals", [])],
            "signal_codes": s.get("signals", []),
            "text": text, "details": details(ctx, s["action"], resolved),
            "after": s.get("after", []), "run_at": s.get("run_at_resolved"),
            "error": (error.get("zh") if ctx.lang == "zh" else error.get("en")) if error else None,
            "error_code": error.get("code") if error else None,
            "irreversible": bool(s.get("irreversible")),
            # a salary split or a savings plan drawn before the yes (app/charts.py)
            "chart": charts.preview(s["action"], resolved, ctx.lang) if s.get("status") == "pending" else None,
            "fen": (resolved or {}).get("fen"),
            "purpose": s.get("purpose"), "purpose_needed": bool(s.get("purpose_needed")),
            "purpose_options": purpose_options(ctx.lang) if s.get("purpose_needed") or s.get("purpose") else None,
            # an order's kind of shop, and the real shop chosen for it, if any (the card offers real shops nearby)
            "shop_kind": (resolved or {}).get("merchant") if s["action"] == "merchant_order" else None,
            "shop_place": (resolved or {}).get("place") if s["action"] == "merchant_order" else None,
            # a table booked from a screen: its code, which the chat's reply would otherwise be the only place to see
            "booking": action.card(ctx, resolved, s["result"]) if s["action"] == "book_table" and s.get("status") == "done"
            and s.get("result") else None,
        })
    cooling = executor.cooling_until(plan)
    return {"id": plan.id, "status": plan.status, "tier": plan.tier, "source": plan.source, "model": plan.model,
            "planned_ms": plan.planned_ms, "flags": plan.flags,
            "approval_hash": plan.approval_hash if plan.status == "awaiting_approval" else None,
            "cooling_until": cooling.isoformat() if cooling else None, "checks": plan.checks or [],
            "ask": plan.ask, "steps": steps, "created_at": plan.created_at, "request": plan.request,
            "scope": scope(ctx, plan), "guardian": guardian_view(ctx, plan)}


def guardian_view(ctx: Ctx, plan: Plan) -> dict | None:
    """A large payment held for a family guardian's yes (亲情守护 · 大额确认): who was asked, until when, how it ended."""
    from app.agent import guardian

    if plan.status not in ("awaiting_guardian", "done", "scheduled", "cancelled", "failed", "rolled_back"):
        return None
    return guardian.request_view(ctx.session, guardian.latest_request(ctx.session, plan.id), ctx.lang)

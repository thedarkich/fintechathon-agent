"""Plan lifecycle (docs/SPEC.md §6).

prepare: resolve every step against the customer's records, decide its tier, run green queries
         whose inputs are ready, and ask for approval of the rest.
approve: the exact approved details (by hash) at the approved tier, verified when red; a large payment then waits for
         a family guardian's yes when the customer turned that on (awaiting_guardian, agent/guardian.py).
execute: run steps in dependency order, committing after each. A failing step rolls back its own
         partial work and the plan's earlier steps are compensated where that is safe.
"""

import copy
import hashlib
import hmac
import math
import re
from dataclasses import replace
from datetime import date, datetime, time, timedelta

from pydantic import ValidationError
from sqlalchemy.orm.attributes import flag_modified

from app import clock
from app.agent import audit, compliance, policy, screening
from app.agent.actions import REGISTRY
from app.agent.core import TIERS, Ask, Ctx, Refuse
from app.bank.ledger import BankError
from app.bank.transfers import ResultUnknown
from app.clock import CST
from app.models import Conversation, Notification, Plan, now_iso

REF = re.compile(r"^\$(s\d{1,2})\.([a-z_]+)$")
FINISHED = {"done", "failed", "cancelled", "skipped", "compensated"}


class PlanError(Exception):
    def __init__(self, status: int, code: str, en: str, zh: str):
        super().__init__(en)
        self.status, self.code, self.en, self.zh = status, code, en, zh


# A payment that looks like a scam can be confirmed only a little while after its card last changed, so the warning
# is read before the yes. Set from the settings when the server starts (Runtime); the tests turn it off.
COOLING_OFF_SECONDS = 15
COOLING_SIGNALS = {"S_SCAM_PURPOSE", "S_SCAM_WORDS"}


def cooling_until(plan: Plan) -> datetime | None:
    """When a scam-like payment on this plan may be confirmed; None when there is nothing to wait for."""
    if not COOLING_OFF_SECONDS or plan.status != "awaiting_approval":
        return None
    if not any(set(s.get("signals") or []) & COOLING_SIGNALS for s in plan.steps if s.get("status") == "pending"):
        return None
    return clock.parse(plan.updated_at) + timedelta(seconds=COOLING_OFF_SECONDS)


def cooling_left(plan: Plan) -> int:
    until = cooling_until(plan)
    if until is None:
        return 0
    return max(0, math.ceil((until - datetime.now(until.tzinfo)).total_seconds()))


def check_cooling(plan: Plan) -> None:
    if left := cooling_left(plan):
        raise PlanError(409, "COOLING_OFF", f"Take a moment with the warning above: you can confirm in {left} seconds.",
                        f"请先看清上面的提醒，{left} 秒后才能确认。")


def save(plan: Plan, steps: list[dict]) -> None:
    plan.steps = copy.deepcopy(steps)
    plan.updated_at = now_iso()
    flag_modified(plan, "steps")


def order(steps: list[dict]) -> list[dict]:
    done, result = set(), []
    remaining = list(steps)
    while remaining:
        for step in remaining:
            if all(d in done for d in step.get("after", [])):
                result.append(step)
                done.add(step["id"])
                remaining.remove(step)
                break
        else:
            raise PlanError(422, "CYCLE", "The plan's steps depend on each other in a loop.", "计划步骤存在循环依赖。")
    return result


def substitute(value, results: dict):
    if isinstance(value, str):
        match = REF.match(value)
        if match and match.group(1) in results and match.group(2) in (results[match.group(1)] or {}):
            return results[match.group(1)][match.group(2)]
        return value
    if isinstance(value, dict):
        return {k: substitute(v, results) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, results) for v in value]
    return value


def run_time(ctx: Ctx, step: dict, results: dict) -> datetime | None:
    spec = step.get("run_at")
    if not spec:
        return None
    if isinstance(spec, dict):
        source, _, field_name = str(spec.get("ref", "")).partition(".")
        base = (results.get(source) or {}).get(field_name)
        if not base:
            raise Refuse("BAD_SCHEDULE", "无法确定执行时间。", "I couldn't work out when to run this step.")
        day = clock.to_date(base) + timedelta(days=int(spec.get("offset_days", 0)))
        moment = datetime.combine(day, time(9, 0), CST)
    else:
        value = str(spec)
        moment = clock.parse(value.replace(" ", "T")) if len(value) > 10 else datetime.combine(
            date.fromisoformat(value), time(9, 0), CST)
    return moment if moment > ctx.now else None


def approval_hash(plan: Plan, steps: list[dict]) -> str:
    pending = [(s["id"], s["action"], s.get("resolved"), s.get("tier"), s.get("run_at_resolved"))
               for s in steps if s.get("status") == "pending"]
    body = audit.canonical([plan.id, pending])
    return hashlib.sha256(body.encode()).hexdigest()


def results_of(steps: list[dict]) -> dict:
    return {s["id"]: s.get("result") for s in steps if s.get("status") == "done"}


def fail_step(ctx: Ctx, plan: Plan, step: dict, code: str, zh: str, en: str) -> None:
    step.update(status="failed", error={"code": code, "zh": zh, "en": en})
    audit.append(ctx.session, ctx.user.id, "step_failed", {"step": step["id"], "action": step["action"], "code": code}, plan.id)


def prepare(ctx: Ctx, plan: Plan) -> Plan:
    ctx.plan = plan
    steps = copy.deepcopy(plan.steps)
    results = results_of(steps)
    earlier_by_day: dict[date, int] = {}
    earlier_by_payee: dict[str | None, int] = {}
    plan.ask = None
    for step in order(steps):
        if step.get("status") in FINISHED:
            continue
        action = REGISTRY[step["action"]]
        try:
            parsed = action.args.model_validate(substitute(step["args"], results))
        except ValidationError as exc:
            fields = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]})
            fail_step(ctx, plan, step, "BAD_ARGS", f"参数无效：{', '.join(fields)}", f"Invalid details: {', '.join(fields)}")
            plan.status = "failed"
            save(plan, steps)
            return plan
        try:
            resolved = action.resolve(ctx, parsed)
            when = run_time(ctx, step, results)
        except Ask as ask:
            plan.status = "clarifying"
            plan.ask = {"step_id": step["id"], "field": ask.field, "zh": ask.zh, "en": ask.en, "options": ask.options}
            audit.append(ctx.session, ctx.user.id, "clarification", {"step": step["id"], "field": ask.field,
                                                                     "options": len(ask.options)}, plan.id)
            save(plan, steps)
            return plan
        except Refuse as refusal:
            fail_step(ctx, plan, step, refusal.code, refusal.zh, refusal.en)
            plan.status = "failed"
            save(plan, steps)
            return plan
        except ValueError as exc:
            if "amount out of range" not in str(exc):
                raise
            # above ¥10,000,000 (money.MAX_FEN): no account here can move it, so the step is refused, not a crash
            fail_step(ctx, plan, step, "AMOUNT_OUT_OF_RANGE", "金额超出范围，请核对后重新输入。",
                      "That amount is out of range. Check it and try again.")
            plan.status = "failed"
            save(plan, steps)
            return plan
        if step.get("purpose"):  # the customer's own answer on the slip, never a planner argument
            resolved["purpose"] = step["purpose"]
        step["resolved"] = resolved
        step["run_at_resolved"] = clock.iso(when) if when else None
        audit.append(ctx.session, ctx.user.id, "resolution", {"step": step["id"], "action": step["action"],
                                                              "resolved": resolved}, plan.id)
        pay_day = date.fromisoformat(resolved["pay_day"]) if resolved.get("pay_day") else (
            when.date() if when else ctx.today)
        payee = resolved.get("payee_id") or resolved.get("phone")  # a number from the phone directory has no row yet
        decision = policy.decide(ctx, action, resolved, pay_day=pay_day,
                                 earlier_same_day_fen=earlier_by_day.get(pay_day, 0),
                                 earlier_to_payee_fen=earlier_by_payee.get(payee, 0), flagged=bool(plan.flags),
                                 scam=bool(set(plan.flags or []) & set(screening.SCAM_FLAGS)))
        if action.payment:
            earlier_by_day[pay_day] = earlier_by_day.get(pay_day, 0) + decision["payment_fen"]
            earlier_by_payee[payee] = earlier_by_payee.get(payee, 0) + decision["payment_fen"]
        if later := policy.safer_arrival(action, resolved, decision):  # shown on the slip and covered by its hash
            resolved.update(arrival=later[0], arrival_reason=later[1])
        step.update(tier=decision["tier"], rule=decision["rule"], signals=decision["signals"],
                    day_total_fen=decision["day_total_fen"],
                    purpose_needed=policy.purpose_needed(action, resolved, decision) and not step.get("purpose"))
        audit.append(ctx.session, ctx.user.id, "policy", {"step": step["id"], **decision}, plan.id)
        if decision["over_cap"]:
            fail_step(ctx, plan, step, "OVER_DAILY_CAP", *policy.over_cap_text(decision["day_total_fen"]))
            plan.status = "failed"
            save(plan, steps)
            return plan
        if decision["own_limit"]:
            fail_step(ctx, plan, step, decision["own_limit"], *policy.own_limit_text(ctx, decision["own_limit"],
                                                                                     decision["day_total_fen"]))
            plan.status = "failed"
            save(plan, steps)
            return plan
        if decision["blocked_by"]:
            fail_step(ctx, plan, step, "LOCKED", "安全锁已开启，该操作暂时不能执行。",
                      "A safety lock is on, so this step can't run right now.")
            step["error"]["lock"] = decision["blocked_by"]
            plan.status = "failed"
            save(plan, steps)
            return plan
        deps_done = all(d in results for d in step.get("after", []))
        if action.query and when is None and deps_done:
            try:
                step["result"] = action.run(ctx, resolved)
            except (BankError, Refuse) as exc:  # e.g. model-written analysis code that fails in the sandbox
                fail_step(ctx, plan, step, exc.code, exc.zh, exc.en)
                plan.status = "failed"
                save(plan, steps)
                return plan
            step["status"] = "done"
            results[step["id"]] = step["result"]
            audit.append(ctx.session, ctx.user.id, "step_done", {"step": step["id"], "action": step["action"]}, plan.id)
            after_run(ctx, plan, step)
        else:
            step["status"] = "pending"
    pending = [s for s in steps if s.get("status") == "pending"]
    if not pending:
        plan.status = "done"
        plan.checks = None
    else:
        plan.tier = max((s["tier"] for s in pending), key=lambda t: TIERS[t])
        plan.status = "awaiting_approval"
        plan.approval_hash = approval_hash(plan, steps)
        audit.append(ctx.session, ctx.user.id, "approval_requested",
                     {"tier": plan.tier, "steps": [s["id"] for s in pending], "hash": plan.approval_hash}, plan.id)
        # checked again whenever the plan changes (an edit, a step taken off, a budget raised)
        plan.checks = compliance.for_plan(ctx, plan, steps, lambda s: REGISTRY[s["action"]].describe(ctx, s["resolved"])) or None
    save(plan, steps)
    return plan


def check_compliance(plan: Plan) -> None:
    if bad := compliance.failed(plan):
        raise PlanError(409, "CHECK_FAILED", bad["en"], bad["zh"])


def approve(ctx: Ctx, plan: Plan, supplied_hash: str, *, verified: bool, method: str | None = None) -> Plan:
    if plan.status != "awaiting_approval" or not plan.approval_hash:
        raise PlanError(409, "NOT_AWAITING", "This plan is not waiting for approval.", "该计划不在待确认状态。")
    if not hmac.compare_digest(supplied_hash or "", plan.approval_hash):
        raise PlanError(409, "PLAN_CHANGED", "The plan changed. Review it again.", "计划内容已变化，请重新确认。")
    check_cooling(plan)
    check_compliance(plan)
    if plan.tier == "red" and not verified:
        raise PlanError(403, "VERIFICATION_REQUIRED", "This needs strong verification.", "该操作需要强验证。")
    if any(s.get("status") == "pending" and s.get("purpose_needed") for s in plan.steps):
        raise PlanError(409, "PURPOSE_NEEDED", "Say what this payment is for first.", "请先选择这笔付款的用途。")
    steps = copy.deepcopy(plan.steps)
    for step in steps:
        if step.get("status") == "pending":
            step["approved_tier"] = step["tier"]
    plan.approved_at = now_iso()
    if verified:
        plan.verified_at = plan.approved_at
    save(plan, steps)
    audit.append(ctx.session, ctx.user.id, "approved", {"tier": plan.tier, "verified": verified, "method": method,
                                                        "hash": plan.approval_hash}, plan.id)
    # 亲情守护 · 大额确认: when the customer asked a family guardian to confirm their large payments, a red payment
    # they have just verified waits for that guardian's yes (agent/guardian.py). An extra gate after the customer's
    # own, decided by code from the tiers above; the guardian's yes then runs execute(), which checks every step again.
    from app.agent import guardian

    if verified and guardian.needs_confirmation(ctx.session, plan):
        guardian.hold(ctx, plan)
        plan.status = "awaiting_guardian"
        save(plan, plan.steps)
        ctx.session.commit()
        return plan
    ctx.session.commit()
    return execute(ctx, plan)


def after_run(ctx: Ctx, plan: Plan, step: dict) -> None:
    scheduled_id = (step.get("meta") or {}).get("scheduled_id")
    if scheduled_id:
        from app.agent.scheduler import scheduled_done

        scheduled_done(ctx, scheduled_id)
    if step["action"] == "handoff":
        conversation = ctx.session.get(Conversation, plan.conversation_id)
        if conversation:
            conversation.escalated = True
            conversation.escalated_reason = (step.get("resolved") or {}).get("reason") or "customer"
            ctx.session.add(conversation)
        audit.append(ctx.session, ctx.user.id, "operator", {"event": "escalated"}, plan.id)


def execute(ctx: Ctx, plan: Plan) -> Plan:
    ctx.plan = plan
    plan_id = plan.id
    steps = copy.deepcopy(plan.steps)
    plan.status = "running"
    failure = None
    reapprove = False
    for step in order(steps):
        if step.get("status") not in ("pending", "waiting"):
            continue
        states = {s["id"]: s.get("status") for s in steps}
        deps = [states.get(d) for d in step.get("after", [])]
        if any(state in ("failed", "cancelled", "skipped", "compensated") for state in deps):
            step["status"] = "skipped"
            continue
        if any(state != "done" for state in deps):
            step["status"] = "waiting"
            continue
        if step.get("run_at_resolved") and clock.parse(step["run_at_resolved"]) > ctx.now:
            step["status"] = "waiting"
            continue
        action = REGISTRY[step["action"]]
        resolved = substitute(step["resolved"], results_of(steps))
        # a scheduled step runs as of its scheduled time, even if the demo clock jumped past it
        step_ctx = replace(ctx, now=clock.parse(step["run_at_resolved"])) if step.get("run_at_resolved") else ctx
        pay_day = date.fromisoformat(resolved["pay_day"]) if resolved.get("pay_day") else step_ctx.today
        decision = policy.decide(step_ctx, action, resolved, pay_day=pay_day, flagged=bool(plan.flags),
                                 scam=bool(set(plan.flags or []) & set(screening.SCAM_FLAGS)))
        if decision["blocked_by"]:
            fail_step(ctx, plan, step, "LOCKED", "安全锁已开启，该步骤未执行。", "A safety lock is on, so this step did not run.")
            failure = step
            break
        if decision["over_cap"]:
            fail_step(ctx, plan, step, "OVER_DAILY_CAP", *policy.over_cap_text(decision["day_total_fen"]))
            failure = step
            break
        if decision["own_limit"]:
            fail_step(ctx, plan, step, decision["own_limit"], *policy.own_limit_text(ctx, decision["own_limit"],
                                                                                     decision["day_total_fen"]))
            failure = step
            break
        if TIERS[decision["tier"]] > TIERS[step.get("approved_tier", "green")]:
            step.update(status="pending", tier=decision["tier"], rule=decision["rule"], signals=decision["signals"],
                        day_total_fen=decision["day_total_fen"])
            audit.append(ctx.session, ctx.user.id, "policy", {"step": step["id"], "recheck": True, **decision}, plan_id)
            reapprove = True
            continue
        audit.append(ctx.session, ctx.user.id, "step_started", {"step": step["id"], "action": step["action"]}, plan_id)
        save(plan, steps)
        ctx.session.commit()
        step_ctx = replace(step_ctx, request=f"{plan_id}:{step['id']}")
        try:
            step["result"] = action.run(step_ctx, resolved)
        except ResultUnknown:
            # the bank's answer never came: look the order up by its number, never send it a second time
            ctx.session.rollback()
            plan = ctx.session.get(Plan, plan_id)
            ctx.plan = plan
            step_ctx = replace(step_ctx, plan=plan)
            found = action.recover(step_ctx, resolved) if action.recover else None
            audit.append(ctx.session, ctx.user.id, "step_unknown", {"step": step["id"], "action": step["action"],
                                                                    "request": step_ctx.request, "found": found is not None}, plan_id)
            if found is None:
                fail_step(ctx, plan, step, "NOT_RECEIVED", "银行没有收到这笔转账，钱没有扣。可以放心重新发起。",
                          "The bank never received this transfer, and no money left your account. It's safe to try again.")
                failure = step
                break
            step["result"] = found
        except (BankError, Refuse) as exc:
            ctx.session.rollback()
            plan = ctx.session.get(Plan, plan_id)
            ctx.plan = plan
            fail_step(ctx, plan, step, exc.code, exc.zh, exc.en)
            failure = step
            break
        except Exception:
            ctx.session.rollback()
            plan = ctx.session.get(Plan, plan_id)
            ctx.plan = plan
            fail_step(ctx, plan, step, "INTERNAL", "执行出错，该步骤没有生效。", "Something went wrong; this step had no effect.")
            failure = step
            break
        step["status"] = "done"
        step["resolved"] = resolved
        audit.append(ctx.session, ctx.user.id, "step_done", {"step": step["id"], "action": step["action"],
                                                             "result": step["result"]}, plan_id)
        after_run(ctx, plan, step)
        save(plan, steps)
        ctx.session.commit()
    if failure is not None:
        for step in steps:
            if step.get("status") in ("pending", "waiting"):
                step["status"] = "skipped"
        compensated = compensate(ctx, plan, steps)
        plan.status = "rolled_back" if compensated else "failed"
    elif reapprove:
        pending = [s for s in steps if s.get("status") == "pending"]
        plan.tier = max((s["tier"] for s in pending), key=lambda t: TIERS[t])
        plan.status = "awaiting_approval"
        plan.approval_hash = approval_hash(plan, steps)
        audit.append(ctx.session, ctx.user.id, "approval_requested",
                     {"tier": plan.tier, "steps": [s["id"] for s in pending], "recheck": True}, plan_id)
        notify(ctx, f"plan:{plan_id}:reapprove:{plan.approval_hash[:8]}", "info",
               "计划中的一步需要您再次确认", "A step in your plan needs approval again",
               "执行前复核发现当天累计金额已超过 ¥1,000，需要强验证。", "A check before running found today's total is now over ¥1,000, so it needs strong verification.")
    elif any(s.get("status") == "waiting" for s in steps):
        plan.status = "scheduled"
    else:
        plan.status = "done"
    save(plan, steps)
    ctx.session.commit()
    return plan


def compensate(ctx: Ctx, plan: Plan, steps: list[dict]) -> int:
    count = 0
    results = results_of(steps)
    for step in reversed(order(steps)):
        if step.get("status") != "done":
            continue
        action = REGISTRY[step["action"]]
        if action.query:
            continue
        if action.compensate is None:
            step["irreversible"] = True
            continue
        try:
            outcome = action.compensate(ctx, substitute(step["resolved"], results), step.get("result") or {})
        except (BankError, Refuse):
            step["irreversible"] = True
            continue
        step["status"] = "compensated"
        step["compensation"] = outcome
        audit.append(ctx.session, ctx.user.id, "compensated", {"step": step["id"], "action": step["action"],
                                                               "outcome": outcome}, plan.id)
        count += 1
    return count


def cancel(ctx: Ctx, plan: Plan, *, rollback: bool) -> Plan:
    ctx.plan = plan
    if plan.status in ("cancelled", "rolled_back"):
        raise PlanError(409, "ALREADY_STOPPED", "This plan was already stopped.", "该计划已停止。")
    if plan.status in ("done", "failed") and not rollback:
        raise PlanError(409, "ALREADY_FINISHED", "This plan has finished. Ask me to undo it instead.", "该计划已完成，可以选择撤销。")
    if plan.status == "awaiting_guardian":  # the guardian's card closes instead of asking
        from app.agent import guardian

        guardian.withdrawn(ctx.session, plan)
    steps = copy.deepcopy(plan.steps)
    stopped = 0
    for step in steps:
        if step.get("status") in ("pending", "waiting"):
            step["status"] = "cancelled"
            stopped += 1
    compensated = compensate(ctx, plan, steps) if rollback else 0
    plan.status = "rolled_back" if compensated else "cancelled"
    plan.ask = None
    audit.append(ctx.session, ctx.user.id, "cancelled", {"stopped": stopped, "compensated": compensated,
                                                         "rollback": rollback}, plan.id)
    save(plan, steps)
    ctx.session.commit()
    return plan


def answer(ctx: Ctx, plan: Plan, value) -> Plan:
    if plan.status != "clarifying" or not plan.ask:
        raise PlanError(409, "NO_QUESTION", "There is no open question on this plan.", "该计划没有待回答的问题。")
    steps = copy.deepcopy(plan.steps)
    step = next(s for s in steps if s["id"] == plan.ask["step_id"])
    field_name = plan.ask["field"]
    options = plan.ask.get("options") or []
    if options and "value" in options[0] and value not in [o["value"] for o in options]:
        raise PlanError(422, "BAD_CHOICE", "Pick one of the offered choices.", "请从给出的选项中选择。")
    name, _, index = field_name.partition(".")
    if index:
        step["args"][name][int(index)] = value
    elif field_name == "risk_assessment":
        pass
    else:
        step["args"][field_name] = value
    audit.append(ctx.session, ctx.user.id, "clarification", {"step": step["id"], "field": field_name, "answered": True}, plan.id)
    save(plan, steps)
    plan.status = "clarifying"
    return prepare(ctx, plan)


def set_purpose(ctx: Ctx, plan: Plan, step_id: str, purpose: str) -> Plan:
    """The customer says what a risky payment is for. It changes the warning, can raise the tier and delay
    arrival, and gives the slip a new hash, so an earlier confirmation can't approve it."""
    if plan.status != "awaiting_approval":
        raise PlanError(409, "NOT_EDITABLE", "Only a plan waiting for approval can be changed.", "只有待确认的计划可以修改。")
    if purpose not in policy.PURPOSES:
        raise PlanError(422, "BAD_CHOICE", "Pick one of the offered choices.", "请从给出的选项中选择。")
    steps = copy.deepcopy(plan.steps)
    step = next((s for s in steps if s["id"] == step_id), None)
    if step is None or step.get("status") != "pending" or not (step.get("purpose_needed") or step.get("purpose")):
        raise PlanError(404, "STEP_NOT_FOUND", "That step doesn't ask what it is for.", "该步骤不需要选择用途。")
    step["purpose"] = purpose
    for key in ("resolved", "tier", "rule", "signals", "status", "approved_tier", "purpose_needed"):
        step.pop(key, None)
    audit.append(ctx.session, ctx.user.id, "purpose", {"step": step_id, "purpose": purpose}, plan.id)
    save(plan, steps)
    return prepare(ctx, plan)


def edit(ctx: Ctx, plan: Plan, step_id: str, args: dict) -> Plan:
    if plan.status != "awaiting_approval":
        raise PlanError(409, "NOT_EDITABLE", "Only a plan waiting for approval can be edited.", "只有待确认的计划可以修改。")
    steps = copy.deepcopy(plan.steps)
    step = next((s for s in steps if s["id"] == step_id), None)
    if step is None or step.get("status") != "pending":
        raise PlanError(404, "STEP_NOT_FOUND", "That step can't be edited.", "该步骤不能修改。")
    action = REGISTRY[step["action"]]
    merged = {**step["args"], **args}
    try:
        action.args.model_validate(merged)
    except ValidationError:
        raise PlanError(422, "BAD_ARGS", "Those details are not valid.", "修改内容无效。") from None
    step["args"] = merged
    for key in ("resolved", "tier", "rule", "signals", "status", "approved_tier"):
        step.pop(key, None)
    audit.append(ctx.session, ctx.user.id, "edited", {"step": step_id, "fields": sorted(args)}, plan.id)
    save(plan, steps)
    return prepare(ctx, plan)


def remove_step(ctx: Ctx, plan: Plan, step_id: str) -> Plan:
    """Take one step off a card before confirming it. The steps that depend on it come off too (they couldn't run),
    and the rest is checked again: a smaller day's total can lower a tier, and the card gets a new approval hash, so
    a yes given to the old card can't confirm the new one."""
    if plan.status != "awaiting_approval":
        raise PlanError(409, "NOT_EDITABLE", "Only a plan waiting for approval can be changed.", "只有待确认的计划可以修改。")
    steps = copy.deepcopy(plan.steps)
    if not any(s["id"] == step_id and s.get("status") == "pending" for s in steps):
        raise PlanError(404, "STEP_NOT_FOUND", "That step isn't waiting on this card.", "这张卡片上没有这一步。")
    gone = {step_id}
    while more := {s["id"] for s in steps if s["id"] not in gone and s.get("status") in ("pending", "waiting")
                   and set(s.get("after", [])) & gone}:
        gone |= more
    if not any(s.get("status") == "pending" and s["id"] not in gone for s in steps):
        raise PlanError(409, "NOTHING_LEFT", "Nothing would be left on the card: cancel it instead.",
                        "去掉后卡片上就什么都不剩了，请直接取消。")
    for s in steps:
        if s["id"] in gone:
            s["status"], s["removed"] = "cancelled", True
    audit.append(ctx.session, ctx.user.id, "step_removed", {"step": step_id, "with": sorted(gone - {step_id})}, plan.id)
    save(plan, steps)
    return prepare(ctx, plan)


def notify(ctx: Ctx, key: str, kind: str, title: str, title_en: str, body: str, body_en: str,
           suggestion: str | None = None, suggestion_en: str | None = None) -> None:
    from sqlmodel import select

    exists = ctx.session.exec(select(Notification).where(Notification.user_id == ctx.user.id, Notification.key == key)).first()
    if exists:
        return
    ctx.session.add(Notification(user_id=ctx.user.id, key=key, at=clock.iso(ctx.now), kind=kind, title=title,
                                 title_en=title_en, body=body, body_en=body_en, suggestion=suggestion,
                                 suggestion_en=suggestion_en))
    audit.append(ctx.session, ctx.user.id, "notification", {"key": key, "kind": kind})

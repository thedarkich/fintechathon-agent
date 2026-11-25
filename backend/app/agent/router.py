"""Which model plans a message: the quick one or the smart one.

Two models from the same family (AI_FAST_MODEL and AI_MODEL, e.g. Qwen Flash and Qwen Max). Fixed rules choose, before
any model is asked, so the choice is instant, the same every time, and can be shown and audited:

- the smart model for anything that needs judgement: wording the screening flagged, a plan for later or for several
  things at once, an open question about spending (it writes the analysis code), a message that leans on what was said
  before, a long message, or one the built-in rules read as several steps or as a complex action;
- the quick model for everything else: one plain request ('我的卡有哪些', '冻结信用卡', 'what's my balance'), small
  talk and questions outside the bank.

After the quick model answers, its plan is looked at once more. A plan that is invalid, marked suspicious, has several
steps or a complex action goes to the smart model after all ('escalated'). If the smart model can't be reached (its
rate limit, say), a valid quick plan is kept, and otherwise the built-in rules plan, as before.

The model never decides its own tier, and neither route changes what code checks afterwards: every plan from either
model is validated, matched to the customer's records, tiered by the bank's rules and approved by the customer.
"""

import re
from dataclasses import dataclass, field

from app.agent.planner import PlanOut

QUICK, SMART = "quick", "smart"

# actions a plan only needs when the request is more than one plain step: code written for an open question, a
# purchase at a partner shop, money set aside, a payment for later, a birthday looked up, a bill split, a receipt read
SMART_ACTIONS = {"analyze", "merchant_order", "reserve_create", "schedule_transfer", "contact_lookup", "collect",
                 "read_receipt"}

PLAN_WORDS = re.compile(
    r"生日|纪念日|计划|安排一下|帮我安排|预留|提前|每月|每个月|每周|每星期|每天|定期|下个月|下周|旅行|婚礼|装修|准备一下|"
    r"birthday|anniversary|every (?:month|week|day)|in advance|next (?:month|week)|set aside|\bplan\b|schedule", re.I)
OPEN_QUESTION = re.compile(
    r"周末|工作日|晚上|早上|凌晨|中午|\d+点(?:以)?[后前]|之后|以来|平均|占比|比例|趋势|最多|最少|最贵|哪个月|哪一天|哪天|"
    r"超过|高于|低于|对比|比较|相比|同比|环比|同期|增长|下降|变化|各自|分别|多少次|几次|"
    r"average|trend|\bmost\b|\bleast\b|compare|weekend|weekday|after \d|before \d|per (?:day|week|month)|how often|"
    r"how many times|each of|versus|\bvs\b", re.I)
SEVERAL = re.compile(r"然后|再帮我|并且|而且|同时|还要|另外|顺便|以及|接着|再把|再给|[，,]再|and then|\balso\b|after that|"
                     r"as well", re.I)
REFERS_BACK = re.compile(r"那个|这个|它|刚才|上一个|上次|改成|换成|还是|同样|一样|也给|that one|\bit\b|\bsame\b|instead|"
                         r"the last one", re.I)
# a time worked out from now ('半小时后', 'after 30 minutes'): the rules can't read it, and the quick model dropped it
# (a 'send in 30 minutes' became an instant transfer), so the smart model plans it
RELATIVE_TIME = re.compile(r"[\d一二两三四五六七八九十半]+\s*(?:个)?(?:分钟|小时|钟头)(?:以?后|之后|以内)|半(?:个)?小时|一会儿?|过会儿?|待会儿?|等会儿?"
                           r"|\b(?:in|after) (?:\d+|an?|half an|a few|one|two|three) (?:minutes?|mins?|hours?|hrs?)\b|\bin half an hour\b"
                           r"|\blater (?:today|tonight)\b|\btonight\b", re.I)
CJK = re.compile(r"[一-鿿]")
LONG_CJK, LONG_LATIN = 32, 100  # characters: past this, a message usually asks for more than one plain thing


@dataclass
class Route:
    tier: str  # QUICK or SMART: the model whose plan is used
    why: list[str] = field(default_factory=list)
    escalated: bool = False  # the quick model answered first, and its plan went to the smart model

    def view(self) -> dict:
        return {"tier": self.tier, "why": self.why, "escalated": self.escalated}


def too_long(text: str) -> bool:
    cjk = len(CJK.findall(text))
    return cjk > LONG_CJK if cjk else len(text) > LONG_LATIN


def choose(text: str, *, flags: list[str], has_history: bool, rules_plan: PlanOut | None,
           attachment: bool = False) -> Route:
    """The model for this message, and why: SMART on any sign that it needs judgement, QUICK otherwise."""
    why = []
    if flags:
        why.append("flagged")
    if attachment:
        why.append("attachment")
    if PLAN_WORDS.search(text):
        why.append("plan")
    if OPEN_QUESTION.search(text):
        why.append("open_question")
    if SEVERAL.search(text):
        why.append("several")
    if has_history and REFERS_BACK.search(text):
        why.append("refers_back")
    if too_long(text):
        why.append("long")
    if RELATIVE_TIME.search(text):
        why.append("relative_time")
    steps = rules_plan.steps if rules_plan else []
    if len(steps) >= 2:
        why.append("rules_several_steps")
    if any(s.action in SMART_ACTIONS for s in steps):
        why.append("rules_complex")
    if why:
        return Route(SMART, why)
    return Route(QUICK, [f"simple:{steps[0].action}" if steps else "simple"])


def escalate(plan: PlanOut, errors: list[str]) -> list[str]:
    """Why the quick model's plan should go to the smart model after all; empty when it can stand."""
    why = []
    if errors:
        why.append("quick_invalid")
    if plan.suspicious:
        why.append("quick_suspicious")
    if len(plan.steps) >= 2:
        why.append("quick_several_steps")
    if any(s.action in SMART_ACTIONS for s in plan.steps):
        why.append("quick_complex")
    return why

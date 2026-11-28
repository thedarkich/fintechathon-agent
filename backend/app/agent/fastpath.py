"""Everyday requests the bank's built-in rules recognise word for word: answered without calling the AI model.

With a model configured, every message used to go to it first (about 4 seconds a plan). The requests below are ones the
built-in planner reads exactly, so when the whole message is one of them, the built-in planner answers in milliseconds
and the model is not called. Anything else, however close ('给妈妈转200要多久到账', '不要给妈妈转200'), still goes to
the model. The patterns are narrow on purpose: a fast wrong answer is worse than a slow right one.

The built-in plan is used only if it is the kind of plan the pattern promises (a transfer pattern must give a transfer);
otherwise the model plans as before. Validation, tiers and approval are the same for both.
"""

import re

from app.agent import knowledge
from app.agent.offline import SUB_NAMES
from app.agent.planner import PlanOut

# politeness and fillers around a request that don't change it ('帮我查一下余额吧', 'please check my balance')
LEAD_ZH = re.compile(r"^(?:小狐[，,]?|请|麻烦你?|帮我|帮忙|我想|我要)+")
LEAD_EN = re.compile(r"^(?:(?:hi|hey|foxy)[, ]+)?(?:please |can you |could you )?")
TAIL = re.compile(r"(?:吧|呢|呀|啊|哦|哈|谢谢|please|thanks|thank you)?[\s。．.,，！!？?~～]*$", re.IGNORECASE)

# a name or relation: not a pronoun ('给他转200' needs the context), and nothing that negates or asks ('给妈妈别转200')
NAME = r"(?:我的?)?(?![他她它谁那这哪])(?:(?![不别没勿吗])[一-龥]){1,4}"
AMOUNT = r"(?:¥|￥)?(?:\d+(?:\.\d{1,2})?[万千]?|[零一二两三四五六七八九十百千万]{1,8})(?:元|块钱|块)?"
NOTE = r"(?:[，,]?(?:备注|附言)[:：]?[一-龥A-Za-z0-9]{1,20})?"
PERIOD = r"(?:上个?月|这个?月|本月|上周|这周|本周|上个?星期|这个?星期|今年|去年|最近(?:一|三|六|半)(?:个月|年))"
CARD = r"(?:虚拟卡|借记卡|信用卡|储蓄卡|工资卡|银行卡|卡)"
SWITCH = r"(?:境外交易|境外支付|境外消费|海外交易|海外支付|网上支付|网上交易|取现|ATM取现|闪付)"
SUB = "(?:" + "|".join(re.escape(s) for s in sorted(SUB_NAMES, key=len, reverse=True)) + ")"

EN_AMOUNT = r"(?:¥|rmb ?|cny ?)?\d+(?:\.\d{1,2})?(?: ?(?:yuan|rmb|cny))?"
EN_NAME = r"(?:my )?[a-z]+(?: [a-z]+)?"
EN_PERIOD = r"(?:last|this) (?:month|week|year)"
EN_CARD = r"(?:virtual |debit |credit )?card"

TRANSFERS = {"transfer", "phone_transfer"}
SPENDING = {"spending", "report", "transactions"}

# (what it is, the actions its plan may contain, the patterns that must match the whole message)
FAST: list[tuple[str, set[str], list[str]]] = [
    ("balance", {"balance"}, [
        r"(?:查(?:一下|询|查)?|看(?:一下|看)?)?(?:我的?)?(?:账户|卡里|卡上|银行卡)?的?余额(?:还有多少|还剩多少|是多少|多少)?",
        r"(?:我的?)?(?:卡里|账户里|账上)?(?:还有|还剩)多少钱",
        r"(?:what'?s |what is |check |show (?:me )?)?(?:my )?(?:account )?balances?",
        r"how much (?:money )?(?:do i have|have i got)(?: left)?",
    ]),
    ("transfer", TRANSFERS, [
        rf"给{NAME}(?:转账?|打|汇){AMOUNT}{NOTE}",
        rf"(?:转|打|汇){AMOUNT}给{NAME}{NOTE}",
        rf"(?:send|transfer|pay) {EN_AMOUNT} to {EN_NAME}",
        rf"(?:send|pay) {EN_NAME} {EN_AMOUNT}",
    ]),
    ("monthly transfer", {"schedule_transfer"}, [
        rf"每个?月(?:\d{{1,2}}|[一二三四五六七八九十]{{1,3}})[号日]给{NAME}转{AMOUNT}",
    ]),
    ("spending", SPENDING, [
        rf"{PERIOD}的?钱?都?花(?:在|到)?(?:哪(?:儿|里)?(?:了|去了)?|了多少钱?)",
        rf"{PERIOD}的?(?:消费|支出|开销)(?:分析|情况|统计)?",
        rf"{PERIOD}的?(?:月报|年报|报告|账单报告|消费报告)",
        r"(?:去年|今年)全年的?(?:报告|账单|收支)",
        rf"where did (?:my|all my) money go(?: {EN_PERIOD})?",
        rf"how much did i spend {EN_PERIOD}",
    ]),
    ("unusual transactions", {"anomalies"}, [
        r"(?:查(?:一下)?|看(?:一下|看)?)?(?:最近|这个月|上个月)?有没有(?:什么)?(?:异常|可疑)的?(?:交易|消费|扣款)",
        r"(?:查(?:一下)?|看(?:一下|看)?)?(?:最近的?)?(?:异常|可疑)的?(?:交易|消费|扣款)",
        r"(?:any |are there any )?(?:unusual|suspicious) (?:transactions|charges|payments)|anything suspicious",
    ]),
    ("cards", {"card_freeze", "card_unfreeze", "card_report_lost", "card_restrict", "cards"}, [
        rf"(?:冻结|锁定|锁住)(?:我的?)?(?:那张)?{CARD}",
        rf"解冻(?:我的?)?(?:那张)?{CARD}",
        rf"挂失(?:我的?)?{CARD}",
        rf"(?:关闭|关掉|开通|打开|开启)(?:我的?)?(?:{CARD}的?)?{SWITCH}(?:功能)?",
        r"(?:我的|我有哪些|查看?(?:一下)?我的)(?:银行)?卡",
        rf"(?:freeze|unfreeze) (?:my )?{EN_CARD}",
        r"(?:show )?my cards",
    ]),
    ("subscriptions", {"subscriptions", "subscription_cancel"}, [
        r"我?都?有哪些(?:自动续费|订阅)",
        r"(?:查(?:一下|看)?)?我的(?:自动续费|订阅)",
        rf"取消(?:我的?)?{SUB}的?(?:会员|订阅|自动续费|连续包月|包月)?",
        r"(?:show )?my subscriptions|what subscriptions do i have",
        rf"cancel (?:my )?{SUB}(?: subscription| membership)?",
    ]),
    ("investments", {"wealth_holdings", "risk_assessment", "wealth_recommend", "wealth_products"}, [
        r"我的(?:理财|持仓|基金|投资)(?:收益)?",
        r"(?:做(?:一下|个)?)?风险(?:评估|测评)",
        r"推荐(?:一个|一款|个)?(?:稳健|保守|低风险)?的?理财(?:产品)?",
        r"(?:show )?my (?:investments|holdings|portfolio)",
        r"recommend (?:a |an )?(?:low-risk |safe |conservative )?(?:product|investment)",
    ]),
    ("bookings", {"reservations"}, [r"我的(?:订座|订位)(?:记录)?", r"(?:show )?my (?:bookings|reservations)"]),
    ("safe to spend", {"safe_to_spend"}, [
        r"(?:这个月|本月|月底前)?(?:我)?(?:还能|还可以)花多少钱?",
        r"(?:我的?)?钱(?:还)?够(?:不够)?花到(?:发工资|月底)(?:吗)?",
        r"how much (?:can|could) i (?:still )?spend(?: until payday| this month)?",
    ]),
    ("greeting", set(), [r"你好|您好|在吗|你(?:能|可以|会)(?:做|干)?(?:什么|啥)", r"hello|hi|hey|what can you do"]),
]
COMPILED = [(kind, actions, re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE))
            for kind, actions, patterns in FAST]

def normal(text: str) -> str:
    """The request without politeness, fillers, end punctuation and (in Chinese) spaces; English in lower case."""
    text = TAIL.sub("", text.strip())
    if re.search(r"[一-龥]", text):
        return LEAD_ZH.sub("", re.sub(r"\s+", "", text))
    return LEAD_EN.sub("", re.sub(r"\s+", " ", text.lower()))


def match(text: str) -> tuple[str, set[str]] | None:
    """Which everyday request the whole message is, if it is one."""
    from app.agent.offline import CLOSING

    if CLOSING.fullmatch(text.strip()):
        return "closing", set()  # answered by the rules at once: no model call for 'thanks'
    if knowledge.TRANSFER_PROCEDURE.fullmatch(text.strip()):
        return "how it works", {"explain"}
    said = normal(text)
    if not said or len(said) > 40:
        return None
    for kind, actions, pattern in COMPILED:
        if pattern.fullmatch(said):
            return kind, actions
    # one plain question about how things work, with no number and no second request in it ('转错了怎么办')
    if knowledge.asks(said) and not re.search(r"\d|[，,；;]", said) and knowledge.match(said):
        return "how it works", {"explain"}
    return None


def accepts(found: tuple[str, set[str]], plan: PlanOut) -> bool:
    """The built-in plan is the kind the pattern promises: steps of the expected actions, or a greeting's answer."""
    _, actions = found
    if not actions:
        return not plan.steps
    return bool(plan.steps) and plan.ask is None and all(step.action in actions for step in plan.steps)

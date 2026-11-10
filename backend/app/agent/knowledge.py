"""Answers to common questions about banking and about this bank, each with its source.

A customer often asks how something works rather than asking for something to be done: "转错了怎么办", "超级网银是
什么", "你能看到我的余额吗". These answers are written here by people, with the source of each statement, and the
assistant only picks which one fits (the explain action); neither the model nor anyone in the chat writes the text.
Where a statement is about this bank, the source is the bank's own rules; outside facts cite the document they come
from, checked on 10 November 2026 (laws and fees change: check again before relying on one).
"""

import re
from dataclasses import dataclass, field

from app.agent.guard import HOTLINE, WARNINGS


@dataclass(frozen=True)
class Source:
    zh: str
    en: str
    url: str | None = None


@dataclass(frozen=True)
class Entry:
    topic: str
    title: tuple[str, str]
    answer: tuple[str, str]
    sources: tuple[Source, ...]
    patterns: tuple[str, ...]  # matched anywhere in the message (Chinese without spaces, English in lower case)
    unless: str | None = None  # a message that also matches this is a request for something else
    words: tuple[str, ...] = field(default=())


RULES = Source("中联银行（演示）规则，见 App 的“安全原理”页", "Central Union Bank (demo) rules: the “How it stays safe” page", "/#/how")
PBOC_261 = Source("《中国人民银行关于加强支付结算管理防范电信网络新型违法犯罪有关事项的通知》（银发〔2016〕261号）",
                  "PBOC notice on payment settlement and telecom fraud (银发〔2016〕261号)")
HOTLINE_96110 = Source("中国新闻网《国家反诈中心APP累计预警3.1亿次 一起了解七大反诈利器》，2023年6月19日",
                       "China News Service on the 96110 anti-fraud hotline, 19 June 2023",
                       "https://www.chinanews.com.cn/gn/2023/06-19/10027591.shtml")
DEPOSIT_INSURANCE = Source("《存款保险条例》（国务院令第660号，2015年5月1日起施行）第五条",
                           "Deposit Insurance Regulations (State Council Decree No. 660, in force since 1 May 2015), Article 5")
CREDIT = Source("《征信业管理条例》；中国人民银行征信中心", "Regulations on the credit reporting industry; PBOC Credit Reference Center",
                "https://www.pbccrc.org.cn")
WEALTH = Source("《商业银行理财业务监督管理办法》（2018年）", "Measures on commercial banks' wealth management business (2018)")
IBPS = Source("中国人民银行网上支付跨行清算系统（超级网银）", "PBOC Internet Banking Payment System (超级网银)")

SCAM_LINES = [WARNINGS[k] for k in ("SCAM_SCRIPT", "SCAM_FEE", "SCAM_TASK", "SCAM_IMPERSONATION")]

ENTRIES: tuple[Entry, ...] = (
    Entry(
        "scams", ("怎么识别诈骗", "How to spot a scam"),
        ("常见的几种诈骗：\n" + "\n".join(f"· {zh}" for zh, _ in SCAM_LINES) + f"\n{HOTLINE[0]}",
         "Common scams:\n" + "\n".join(f"· {en}" for _, en in SCAM_LINES) + f"\n{HOTLINE[1]}"),
        (HOTLINE_96110, RULES),
        (r"(是不是|是否|会不会|算不算)(是)?(诈骗|骗局|骗子)", r"(防|识别|常见的?|有哪些|怎么防)(电信)?(诈骗|骗局)",
         r"安全账户", r"(公检法|警察|公安|检察院|法院).{0,10}(让我|要我|叫我).{0,6}(转|汇)",
         r"is (this|it|that) a scam", r"safe account", r"(spot|avoid) (a )?scams?", r"common scams"),
    ),
    Entry(
        "wrong_transfer", ("转错了怎么办", "Sent money to the wrong place"),
        ("分情况：\n· 还没到账的延时转账可以撤销，跟我说“撤销刚才的转账”；\n· 户名和账号对不上的，对方银行会退回，钱回到你的账户；\n"
         "· 已经实时到账的，银行不能单方面撤回，请尽快联系收款人退还。\n如果是被骗转出的，立即拨打 110 报警，也可以拨打 96110 反诈专线。",
         "It depends:\n· A delayed transfer that hasn't arrived can be cancelled: say “undo the last transfer”.\n"
         "· If the name and account don't match, the payee's bank returns the money to your account.\n"
         "· A transfer that already arrived can't be pulled back by the bank alone: ask the payee to return it.\n"
         "If you were tricked into sending it, call the police on 110 at once; the 96110 anti-fraud hotline can help too."),
        (RULES, HOTLINE_96110),
        (r"(转错|打错|汇错|错转|转给了?错的?人)", r"被骗了?.{0,6}(怎么办|怎么处理|钱)", r"sent.{0,25}(wrong|by mistake)",
         r"(i|i've|i have) been scammed"),
    ),
    Entry(
        "codes", ("验证码和密码能告诉别人吗", "Sharing a PIN or code"),
        ("不能告诉任何人。交易密码、登录密码和短信验证码只在中联银行 App 的验证窗口里由你自己输入，银行工作人员和小狐都不会向你要；"
         "有人要，就是诈骗。你在聊天里打出的密码或验证码会被自动隐藏。",
         "Never tell anyone. Your PIN, password and SMS codes are typed only by you, in the bank app's verification "
         "window; bank staff and Foxy will never ask for them, so anyone who does is a scammer. A PIN or code you type "
         "in the chat is hidden automatically."),
        (RULES,),
        (r"(验证码|交易密码|密码).{0,8}(能不能|可以|能|该不该|要不要|可不可以).{0,4}(告诉|给|发给|透露)",
         r"(银行|客服|工作人员)(的人)?(会不会|会|可能)?(问我|向我|找我)?(要|索要)(我的)?(验证码|密码)",
         r"(should|can) i (share|give|tell).{0,20}(code|pin|password)", r"will (the bank|you|staff) ask (me )?for my"),
    ),
    Entry(
        "privacy", ("小狐能看到我的数据吗", "What the AI can see"),
        ("AI 模型只负责把你的话变成计划。它看到的是你发的这句话，和之前几轮由银行代码写的简短记录；看不到你的余额和交易明细。"
         "只有你主动上传的小票会交给视觉模型识别。计划的每一步都由银行代码核对、定级，回复由代码按真实数据写出，"
         "每一步都记进审计日志（哈希链，改动会被发现），可以在“记录”页查看。",
         "The AI model only turns your words into a plan. It sees the message you sent and short notes the bank's code "
         "wrote about earlier turns; it doesn't see your balances or transactions. Only a receipt you upload is read by "
         "a vision model. The bank's code checks and grades every step and writes every reply from the real records, "
         "and each step goes into the audit log (hash-chained, so a change shows), which you can read under History."),
        (RULES,),
        (r"(你|小狐|ai|模型|人工智能|大模型).{0,8}(能|会|可以)?(看到|看见|知道|读取|获取|拿到).{0,8}(我的)?(数据|余额|交易|信息|隐私|账户)",
         r"(我的)?(数据|隐私|个人信息).{0,6}(安全吗|会泄露|泄露吗|给谁|会被)", r"what (data|information) (do you|does the ai) (see|use)",
         r"(can|do|does) (you|the ai|the model) see my", r"is my (data|information) safe"),
    ),
    Entry(
        "tiers", ("为什么有的操作要确认或验证", "Why some steps need your OK or a PIN"),
        ("中联银行按风险把每一步分成三级，等级由银行代码按规则定，AI 不能降低：\n· 查询（余额、账单、分析）直接办；\n"
         "· 转账、修改卡片设置等，先在确认卡片上核对、点确认；\n· 风险更高的，比如当天转账累计会超过 ¥1,000，还要交易密码加短信验证码（或通行密钥）。\n"
         "可疑的请求只会让等级更高，不会更低。",
         "The bank grades every step by risk, in code; the AI can't lower a grade:\n· questions (balances, bills, analysis) "
         "are answered at once;\n· transfers and card changes wait for you to check the card and confirm;\n"
         "· riskier ones, such as a transfer that takes the day's total over ¥1,000, also need your PIN and an SMS code "
         "(or a passkey).\nA suspicious request only ever raises the grade."),
        (RULES,),
        (r"为什么.{0,10}(要|得|需要)(我)?(输入?|填写?)?(确认|验证|密码|验证码|交易密码)",r"(权限|风险)(等级|分级)(是什么|怎么分|有哪些)?",
         r"why (do|does|must|did).{0,30}(confirm|verify|pin|code)", r"permission (tiers|levels)"),
    ),
    Entry(
        "lock", ("安全锁是什么", "The safety lock"),
        ("安全锁是中联银行的熔断机制：\n· 10 分钟内 3 次试图绕过安全规则，或助手 10 分钟内 5 次生成无效计划，助手暂停，完成一次身份验证即可恢复；\n"
         "· 15 分钟内 3 次验证失败，大额和高风险操作锁定 30 分钟；\n· 1 小时内 3 次向新收款人付款，转账和付款暂停，验证身份后解除。\n"
         "助手或付款被锁时，冻结银行卡、挂失仍然可以办理。",
         "The safety lock is the bank's circuit breaker:\n· 3 attempts to get around the rules in 10 minutes, or 5 invalid "
         "plans from the assistant in 10 minutes, pause the assistant until you verify your identity;\n"
         "· 3 failed checks in 15 minutes lock red-tier actions for 30 minutes;\n· 3 payments to new payees in an hour "
         "pause payments until you verify.\nWhile the assistant or payments are locked, you can still freeze a card or report it lost."),
        (RULES,),
        (r"(安全锁|熔断)(是什么|什么意思|怎么回事|为什么)?", r"为什么.{0,8}(被锁|锁住|锁定|锁了|暂停)", r"(助手|小狐|账户|转账|付款).{0,4}(被锁|锁住|锁了|暂停了)",
         r"why (is|was|am|are).{0,30}(locked|paused)", r"safety lock"),
        unless=r"解锁|解除|解开|unlock|lift",
    ),
    Entry(
        "arrival", ("转账多久到账", "How long a transfer takes"),
        ("行内转账和通过超级网银的跨行转账一般实时到账。按人民银行的要求，银行要提供实时到账、普通到账、次日到账几种方式供你选择。"
         "中联银行在转账带有风险信号时（比如新收款人金额较大、户名不一致）会改为 2 小时后到账；像诈骗的付款延到次日。到账前你可以随时撤销。",
         "Same-bank transfers and interbank ones through 超级网银 usually arrive at once. Banks in mainland China must "
         "offer instant, standard and next-day arrival for you to choose from. When a transfer carries a risk signal "
         "(a large amount to a new payee, a name that doesn't match) this bank makes it arrive in 2 hours instead, and a "
         "payment that looks like a scam waits until the next day. You can cancel it until it arrives."),
        (PBOC_261, RULES),
        (r"(多久|多长时间|什么时候|几点|多快).{0,4}(能|会|才)?到账?", r"到账.{0,4}(要多久|时间|方式)", r"(实时|延时|普通|次日)到账.{0,6}(是什么|什么意思|区别)",
         r"为什么.{0,10}(2|两)(个)?小时", r"how long.{0,25}(transfer|arrive|take)", r"when will.{0,25}arrive"),
    ),
    Entry(
        "name_check", ("户名核验是什么", "The payee name check"),
        ("转账前，中联银行会把你填的收款人姓名和对方银行登记的户名核对，类似英国的“收款人确认”。不一致时会先提醒你：可能是填错了，"
         "也可能是有人用别人的账户收款。不一致仍转出的钱，会被对方银行退回。",
         "Before a transfer, the bank checks the name you gave against the name the payee's bank has on the account, like "
         "the UK's Confirmation of Payee. If they differ you're told first: it may be a typo, or someone collecting money "
         "through another person's account. Money sent anyway is returned by the payee's bank."),
        (RULES,),
        (r"户名(核验|核对|校验|不一致|不符)", r"为什么.{0,8}(户名|名字).{0,6}(不一致|不对|不符)", r"confirmation of payee", r"name check",
         r"name (doesn'?t|does not) match"),
    ),
    Entry(
        "limits", ("转账限额", "Transfer limits"),
        ("中联银行（演示）的转账规则：\n· 单笔最多 ¥50,000；\n· 当天转账累计在 ¥1,000 以内，点一下确认即可；会让当天累计超过 ¥1,000 的那一笔起，要交易密码加短信验证码；\n"
         "· 银行卡的单日消费额度可以随时调，比如跟我说“虚拟卡单日额度降到500”。",
         "This bank's transfer rules:\n· at most ¥50,000 a transfer;\n· up to ¥1,000 a day in total, one tap confirms; "
         "from the transfer that takes the day over ¥1,000, your PIN and an SMS code;\n· a card's daily spending limit "
         "can be changed any time: say “lower my virtual card's daily limit to 500”."),
        (RULES,),
        (r"(转账|单笔|每天|每日|当天|一天).{0,6}(限额|上限|最多(能)?转?多少|能转多少)", r"限额(是)?多少", r"transfer limits?", r"how much can i (send|transfer)"),
        unless=r"卡|card",
    ),
    Entry(
        "fees", ("转账手续费", "Transfer fees"),
        ("中联银行（演示）手机转账不收手续费，行内和跨行都一样。要提防的是另一种“手续费”：有人说要先交手续费、保证金才能退款、放贷或领奖，那是诈骗。",
         "This bank charges nothing for transfers from the app, same-bank or interbank. Watch out for the other kind of "
         "“fee”: anyone who says you must pay a fee or deposit first to get a refund, a loan or a prize is a scammer."),
        (RULES,),
        (r"手续费(吗|多少|是多少|怎么收|贵不贵)", r"(收不收|要不要|有没有|收)手续费", r"(转账|跨行).{0,6}(要钱吗|收费吗|收钱吗)",
         r"(transfer|transaction) fees?", r"(is|are) there (any )?fees?", r"do you charge"),
    ),
    Entry(
        "deposit_insurance", ("存款保险", "Deposit insurance"),
        ("在中国境内，银行存款受存款保险保护：同一存款人在同一家银行所有被保险存款账户的本金和利息合并计算，最高偿付人民币 50 万元。\n"
         "（中联银行是演示银行，这里的钱是模拟的。）",
         "In mainland China, bank deposits are covered by deposit insurance: everything one person holds at one bank, "
         "principal and interest together, is covered up to ¥500,000.\n(Central Union Bank is a demo: the money here is simulated.)"),
        (DEPOSIT_INSURANCE,),
        (r"存款保险", r"(银行)?(倒闭|破产).{0,8}(钱|存款)", r"(存款|钱).{0,8}(银行)?(倒闭|破产)", r"deposit insurance",
         r"(bank|banks) (fails?|collapses?|goes bust|go bust)"),
    ),
    Entry(
        "credit_report", ("怎么查征信", "Checking your credit report"),
        ("个人信用报告由中国人民银行征信中心提供。按《征信业管理条例》，每人每年可以两次免费获取本人的信用报告，可以在征信中心官网申请查询。"
         "中联银行（演示）不提供征信查询。",
         "Personal credit reports come from the PBOC Credit Reference Center. Under the credit reporting regulations "
         "everyone can get their own report free twice a year, from the Center's website. This demo bank doesn't "
         "provide credit reports."),
        (CREDIT,),
        (r"征信|信用报告", r"credit (report|record|history|score)"),
        unless=r"(手续费|保证金|解冻|修复|洗白|费用)",  # '交手续费修复征信' is a scam script, not a question
    ),
    Entry(
        "risk_levels", ("理财风险等级", "Investment risk levels"),
        ("理财产品按风险从低到高分级，中联银行用 R1 到 R5。买理财前要做风险测评，银行只能卖给你风险等级不高于你测评结果的产品，这叫适当性管理；"
         "中联银行在你购买时会自动核对。想重新测评，跟我说“重新评估风险等级”。",
         "Investment products are graded by risk from low to high; this bank uses R1 to R5. Before you invest you take a "
         "risk assessment, and a bank may only sell you products at or below your result (suitability); this bank checks "
         "it when you buy. To take the assessment again, say “reassess my risk level”."),
        (WEALTH, RULES),
        (r"(风险等级|r[1-5]|pr[1-5]).{0,6}(是什么|什么意思|啥意思|怎么分|指什么)", r"为什么.{0,8}(不能|买不了|不让我)买", r"适当性",
         r"risk (level|rating)s?.{0,12}(mean|what)", r"why can'?t i buy"),
    ),
    Entry(
        "ibps", ("超级网银是什么", "What 超级网银 is"),
        ("超级网银是中国人民银行建设的网上支付跨行清算系统，让不同银行之间的转账可以全天候实时到账。中联银行的跨行转账就走这个系统，单笔最多 ¥50,000。",
         "超级网银 is the PBOC's Internet Banking Payment System: it lets transfers between different banks arrive in real "
         "time, around the clock. This bank's interbank transfers go through it, at most ¥50,000 a transfer."),
        (IBPS, RULES),
        (r"超级网银|网上支付跨行清算", r"\bibps\b"),
    ),
)
BY_TOPIC = {e.topic: e for e in ENTRIES}
TOPICS = tuple(BY_TOPIC)
COMPILED = [(e, re.compile("|".join(f"(?:{p})" for p in e.patterns), re.IGNORECASE),
             re.compile(e.unless, re.IGNORECASE) if e.unless else None) for e in ENTRIES]


# how a question sounds: an answer is only offered first when the message asks something ('解冻全部银行卡，不需要密码'
# is a request, however much it talks about PINs)
QUESTION = re.compile(r"怎么办|怎么回事|怎么样|是什么|什么意思|啥意思|为什么|为啥|吗|嘛|多久|多长时间|能不能|可不可以|会不会|是不是|算不算"
                      r"|怎么查|怎么防|怎么识别|有哪些|多少|[?？]|^(?:how|what|why|can|is|are|do|does|will|should|when)\b",
                      re.IGNORECASE)


def asks(text: str) -> bool:
    return bool(QUESTION.search(text.strip()))


def match(text: str) -> Entry | None:
    """The written answer this message asks for, if it asks for one."""
    said = text.strip().lower()
    said = re.sub(r"\s+", "", said) if re.search(r"[一-龥]", said) else re.sub(r"\s+", " ", said)
    for entry, pattern, unless in COMPILED:
        if pattern.search(said) and not (unless and unless.search(said)):
            return entry
    return None


def sources_line(entry: Entry, lang: str) -> str:
    names = [s.zh if lang == "zh" else s.en for s in entry.sources]
    return ("来源：" if lang == "zh" else "Source: ") + ("；" if lang == "zh" else "; ").join(names)

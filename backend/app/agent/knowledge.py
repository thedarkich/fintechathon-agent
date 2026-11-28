"""Answers to common questions about banking and about this bank, each with its source.

A customer often asks how something works rather than asking for something to be done: "转错了怎么办", "超级网银是
什么", "你能看到我的余额吗". These answers are written here by people, with the source of each statement, and the
assistant only picks which one fits (the explain action); neither the model nor anyone in the chat writes the text.
Where a statement is about this bank, the source is the bank's own rules; outside facts cite the document they come
from, checked on 10 and 11 November 2026 (laws and fees change: check again before relying on one).
"""

import re
from dataclasses import dataclass, field

from app.agent.guard import HOTLINE, WARNINGS

# A transfer used only as an example in a question about the bank's confirmation process.
TRANSFER_PROCEDURE = re.compile(
    r"what (?:would|will) happen if i (?:sent|send|transferred|transfer) (?:[¥￥]\s*)?"
    r"[\d,]+(?:\.\d{1,2})?(?: (?:yuan|rmb|cny))?(?: to (?:my )?[a-z]+(?: [a-z]+){0,2})?"
    r"[?., ]+(?:explain only[., ]*)?(?:do not|don't) (?:send|transfer)(?: (?:money|it|anything))?[.! ]*",
    re.IGNORECASE,
)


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
MARKET_CALC = Source("中联银行（演示）行情计算：近一年真实日收盘价，见“行情”页和各基金页", "Central Union Bank (demo) market figures: "
                     "a year of real daily closes, on the Markets and fund pages", "/#/markets")
IBPS = Source("中国人民银行网上支付跨行清算系统（超级网银）", "PBOC Internet Banking Payment System (超级网银)")
# checked against the notice's full text on 11 November 2026: one Type I account per bank is 一（一）1, the 24-hour ATM
# delay 二（八）2, the choice of arrival speed 二（八）1
PBOC_261_ATM = Source("《中国人民银行关于加强支付结算管理防范电信网络新型违法犯罪有关事项的通知》（银发〔2016〕261号）二（八）2",
                      "PBOC notice 银发〔2016〕261号, section 2 (8) 2")
PBOC_261_ACCOUNTS = Source("《中国人民银行关于加强支付结算管理防范电信网络新型违法犯罪有关事项的通知》（银发〔2016〕261号）一（一）1",
                           "PBOC notice 银发〔2016〕261号, section 1 (1) 1")
CIVIL_CODE = Source("《中华人民共和国民法典》第九百八十五条（2021年1月1日起施行）",
                    "Civil Code of the PRC, Article 985 (in force since 1 January 2021)")
PIPL = Source("《中华人民共和国个人信息保护法》第六条（2021年11月1日起施行）",
              "Personal Information Protection Law of the PRC, Article 6 (in force since 1 November 2021)",
              "https://paper.people.com.cn/rmrbwap/html/2021-08/23/nw.D110000renmrb_20210823_1-14.htm")

SCAM_LINES = [WARNINGS[k] for k in ("SCAM_SCRIPT", "SCAM_FEE", "SCAM_TASK", "SCAM_IMPERSONATION", "SCAM_HEALTH", "SCAM_INVEST")]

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
         "· 已经实时到账的，银行不能单方面撤回，请尽快联系收款人退还。对方没有根据收下的钱属于不当得利，你有权要求返还，"
         "协商不成可以向法院起诉。\n如果是被骗转出的，立即拨打 110 报警，也可以拨打 96110 反诈专线。",
         "It depends:\n· A delayed transfer that hasn't arrived can be cancelled: say “undo the last transfer”.\n"
         "· If the name and account don't match, the payee's bank returns the money to your account.\n"
         "· A transfer that already arrived can't be pulled back by the bank alone: ask the payee to return it. Money "
         "received without a legal basis is unjust enrichment, which you have the right to get back; if they won't, you "
         "can sue.\n"
         "If you were tricked into sending it, call the police on 110 at once; the 96110 anti-fraud hotline can help too."),
        (RULES, CIVIL_CODE, HOTLINE_96110),
        (r"(转错|打错|汇错|错转|转给了?错的?人)", r"被骗了?.{0,6}(怎么办|怎么处理|钱)", r"sent.{0,25}(wrong|by mistake)",
         r"(i|i've|i have) been scammed"),
        unless=r"atm|柜员机|取款机",  # an ATM transfer has its own answer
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
         "你的手机号、卡号发给模型之前会遮住中间几位，完整号码只留在银行（个人信息只收集实现目的所需的最小范围）。"
         "只有你主动上传的小票会交给视觉模型识别。计划的每一步都由银行代码核对、定级，回复由代码按真实数据写出，"
         "每一步都记进审计日志（哈希链，改动会被发现），可以在“记录”页查看。",
         "The AI model only turns your words into a plan. It sees the message you sent and short notes the bank's code "
         "wrote about earlier turns; it doesn't see your balances or transactions, and phone and card numbers reach it "
         "with the middle hidden (the full number stays with the bank: no more personal data than the purpose needs). "
         "Only a receipt you upload is read by a vision model. The bank's code checks and grades every step and writes every reply from the real records, "
         "and each step goes into the audit log (hash-chained, so a change shows), which you can read under History."),
        (RULES, PIPL),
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
        unless=r"赎回|redeem|sell|wait|要等",  # selling an investment and the scam pause have their own answers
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
        ("中联银行（演示）的转账规则：\n· 单笔最多 ¥50,000，在 App 里每天累计最多付出 ¥50,000，更大的金额请到柜台办理；\n"
         "· 当天转账累计在 ¥1,000 以内，点一下确认即可；会让当天累计超过 ¥1,000 的那一笔起，要交易密码加短信验证码。"
         "过去 24 小时也按同样的 ¥1,000 算，跨过零点分开转不会更宽松；\n"
         "· 银行卡的单日消费额度可以随时调，比如跟我说“虚拟卡单日额度降到500”。",
         "This bank's transfer rules:\n· at most ¥50,000 a transfer, and at most ¥50,000 a day through the app (larger "
         "amounts at a branch counter);\n· up to ¥1,000 a day in total, one tap confirms; from the transfer that takes "
         "the day over ¥1,000, your PIN and an SMS code. The same ¥1,000 applies over the last 24 hours, so splitting a "
         "payment either side of midnight changes nothing;\n· a card's daily spending limit can be changed any time: say "
         "“lower my virtual card's daily limit to 500”."),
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
         "中联银行在你购买时会自动核对。客户等级用 C1 到 C5：保守、稳健、平衡、成长、进取。C4 是成长型，本演示银行允许购买 R1–R4 产品，不能购买 R5；这不代表不会亏损。想重新测评，跟我说“重新评估风险等级”。",
         "Investment products are graded by risk from low to high; this bank uses R1 to R5. Before you invest you take a "
         "risk assessment, and a bank may only sell you products at or below your result (suitability); this bank checks "
         "it when you buy. Customer levels C1–C5 mean Conservative, Cautious, Balanced, Growth and Aggressive. C4 means Growth: this demo bank allows R1–R4 products, but not R5. Losses are still possible. To take the assessment again, say “reassess my risk level”."),
        (WEALTH, RULES),
        (r"(风险等级|r[1-5]|pr[1-5]).{0,6}(是什么|什么意思|啥意思|怎么分|指什么)", r"为什么.{0,8}(不能|买不了|不让我)买", r"适当性",
         r"risk (level|rating)s?.{0,12}(mean|what)", r"why can'?t i buy"),
    ),
    Entry(
        "beta", ("贝塔（β）是什么", "What beta (β) means"),
        ("贝塔（β）看的是一只股票或基金跟着大盘涨跌的幅度。中联银行用近一年的日收盘价，把它每天的涨跌和所在市场的大盘指数比："
         "A股和场内基金对沪深300，港股对恒生指数，美股对标普500。β 1.2 表示大盘涨跌 1% 时它平均涨跌约 1.2%，波动比大盘大；"
         "β 0.5 表示只跟一半；接近 0 表示和大盘关系不大（比如黄金、国债，或跟踪海外市场的基金）；小于 0 表示常和大盘反着走。"
         "β 只说过去跟大盘的关系，不说会不会涨，也不是买卖建议。在“行情”页和每只基金页都能看到，问“纳指ETF的贝塔是多少”也行。",
         "Beta (β) is how far a share or fund has moved with the market. This bank compares its daily moves over the past "
         "year with its own market's index: CSI 300 for A-shares and China-listed funds, the Hang Seng for Hong Kong, the "
         "S&P 500 for US shares. β 1.2 means that when the index moved 1% it moved about 1.2% on average, so it swung more; "
         "β 0.5 means it followed by half; near 0 means it had little to do with the market (gold, government bonds, a fund "
         "on an overseas market); below 0 means it tended to go the other way. Beta only describes the past link with the "
         "market: it doesn't say whether a price will rise and isn't advice. It is on the Markets and fund pages, or ask "
         "“what's the beta of 513100”."),
        (MARKET_CALC,),
        (r"(贝塔|β|beta).{0,6}(是什么|什么意思|啥意思|指什么|怎么看|怎么理解|代表什么)", r"什么是(贝塔|β|beta)",
         r"what('?s| is| does) (a )?(beta|β)( mean)?\b", r"\bbeta (mean|means)\b", r"explain (the )?beta"),
    ),
    Entry(
        "ibps", ("超级网银是什么", "What 超级网银 is"),
        ("超级网银是中国人民银行建设的网上支付跨行清算系统，让不同银行之间的转账可以全天候实时到账。中联银行的跨行转账就走这个系统，单笔最多 ¥50,000。",
         "超级网银 is the PBOC's Internet Banking Payment System: it lets transfers between different banks arrive in real "
         "time, around the clock. This bank's interbank transfers go through it, at most ¥50,000 a transfer."),
        (IBPS, RULES),
        (r"超级网银|网上支付跨行清算", r"\bibps\b"),
    ),
    Entry(
        "atm", ("ATM 转账为什么不是马上到账", "Why an ATM transfer takes 24 hours"),
        ("按人民银行的规定，个人在自助柜员机（ATM）上转账，除了转到自己在同一家银行的账户，银行受理 24 小时后才把钱转出；"
         "这 24 小时内可以向发卡行申请撤销。这是给被骗的人留出反应时间。（在中联银行 App 里转账的规则见“转账多久到账”。）",
         "Under PBOC rules, a transfer made at an ATM, unless it goes to your own account at the same bank, is sent 24 hours "
         "after the bank accepts it, and you can ask your bank to cancel it within those 24 hours: time to react if you were "
         "tricked. (Transfers in this bank's app follow their own rules: ask “how long does a transfer take”.)"),
        (PBOC_261_ATM,),
        (r"(atm|自助柜员机|柜员机|取款机).{0,10}(转账|转错|转钱|撤销|撤回|到账|汇款)", r"atm transfers?"),
    ),
    Entry(
        "account_types", ("Ⅰ类、Ⅱ类、Ⅲ类账户", "Type I, II and III accounts"),
        ("个人银行账户分Ⅰ类、Ⅱ类、Ⅲ类。按人民银行规定，从 2016 年 12 月 1 日起，同一个人在同一家银行只能开一个Ⅰ类户；"
         "已经有Ⅰ类户再开户的，只能开Ⅱ类或Ⅲ类户。Ⅱ类、Ⅲ类户能办的业务和额度有限制，具体以开户银行的说明为准。",
         "Personal bank accounts come in Types I, II and III. Under PBOC rules, since 1 December 2016 one person may hold "
         "only one Type I account at a bank; a further account there is Type II or III, which can do less and has limits "
         "(the bank that opens it says which)."),
        (PBOC_261_ACCOUNTS,),
        (r"(一|二|三|1|2|3|ⅰ|ⅱ|ⅲ|i{1,3})类(户|账户|卡)", r"type (i{1,3}|1|2|3) accounts?", r"(再|多)开.{0,4}(一类|1类|ⅰ类)"),
    ),
    Entry(
        "freeze_or_lost", ("冻结和挂失有什么区别", "Freezing a card or reporting it lost"),
        ("冻结是临时的：卡暂时不能用，点确认就能办，以后可以解冻（解冻要交易密码加短信验证码）。挂失是永久的：这张卡从此停用，"
         "也要交易密码加短信验证码。卡一时找不到，先冻结；确定丢了或被盗，再挂失。安全锁开着时，这两项也随时可以办。",
         "Freezing is for now: the card stops working, one tap does it, and you can unfreeze it later (with your PIN and an "
         "SMS code). Reporting it lost is for good: the card is stopped permanently, also with your PIN and a code. If you "
         "just can't find it, freeze it; once you know it's lost or stolen, report it. Both work even under a safety lock."),
        (RULES,),
        (r"(冻结|锁卡|冻卡).{0,6}(和|跟|与|还是).{0,4}挂失", r"挂失.{0,6}(和|跟|与|还是).{0,4}(冻结|锁卡|冻卡)",
         r"(freeze|lock).{0,25}(or|vs|versus|and).{0,12}report.{0,10}lost"),
    ),
    Entry(
        "cooling_off", ("为什么要等一会儿才能确认", "Why some payments make you wait"),
        ("付款看起来像诈骗时（比如你选的用途是“安全账户”“先交手续费”，或请求里有常见的诈骗说法），确认按钮要等 15 秒才能点，"
         "钱也改到次日到账，到账前可以撤销。这是给你留一点核实的时间：先用对方原来的电话问一问，或拨打 96110 反诈专线。",
         "When a payment looks like a scam (the purpose you chose is a “safe account” or a fee to pay first, or the request "
         "uses a common scam line), Confirm can only be tapped after 15 seconds and the money arrives the next day, so you "
         "can still cancel it. It's time to check: call the person on the number you already had, or the 96110 hotline."),
        (RULES, HOTLINE_96110),
        (r"为什么.{0,10}(要等|等待|倒计时|15秒|十五秒|不能马上确认|不能立刻确认|点不了确认)", r"冷静期",
         r"why (do i have to|must i|can'?t i).{0,20}(wait|confirm)", r"cooling.?off"),
    ),
    Entry(
        "reserve", ("预留的钱是什么", "Money set aside"),
        ("预留是把一笔钱从活期里划出来专款专用，比如生日礼物的预算。计划里的订单从这笔钱里付，合计不能超过预留的金额，"
         "超了卡片上的“合规检查”会拦下，要先提高预算或去掉一单。计划停止并撤销时，没用完的钱退回活期。",
         "Setting money aside moves it out of your current account for one purpose, such as a birthday budget. The plan's "
         "orders are paid from it and can't add up to more than was set aside: the card's compliance check stops it until "
         "you raise the budget or drop an order. If the plan is stopped and undone, what's left goes back to your account."),
        (RULES,),
        (r"(预留|留出来?的钱|专款专用).{0,6}(是什么|什么意思|怎么用|能退|会退|退回|还给)", r"(what|how).{0,20}(money set aside|reserve)"),
    ),
    Entry(
        "membership", ("停了自动扣费，会员还在吗", "Stopping a charge and the membership"),
        ("中联银行能停的是商户从你卡里扣款。商户那边的会员如果开着自动续费，要在商户的 App 里关；如果是在手机应用商店订阅的，"
         "要到应用商店的订阅管理里取消。话费、电费这类停了自动缴费以后，要记得自己按时交。",
         "What the bank can stop is the merchant charging your card. If the merchant renews the membership itself, turn "
         "auto-renew off in the merchant's app, or in your phone's app store subscriptions if you subscribed there. After "
         "stopping an automatic bill such as a phone or power bill, remember to pay it yourself."),
        (RULES,),
        (r"(取消|停了?|关了?|停止).{0,8}(自动扣费|自动续费|代扣).{0,10}(会员|还会扣|还扣|还在|就不扣了)",
         r"(会员|自动续费).{0,8}(还在吗|取消了吗|还会续费)", r"(cancel|stop).{0,25}(still|membership).{0,20}(renew|charge|active)"),
    ),
    Entry(
        "redeem_loss", ("为什么有的赎回要验证", "Why selling at a loss needs your PIN"),
        ("赎回是把理财卖掉，钱回到活期。按现在的市值卖出会少于你投入的本金时，就是把账面亏损变成真的亏损，"
         "中联银行要你输入交易密码和短信验证码确认是你本人；骗子也常催人把理财赎回来再转走。赚钱时赎回，点确认即可。"
         "理财非存款、产品有风险、投资须谨慎。",
         "Redeeming sells an investment back into your current account. If today's value is below what you put in, selling "
         "turns a paper loss into a real one, so the bank asks for your PIN and an SMS code to be sure it's you; scammers "
         "often push people to cash out investments and send the money on. Selling at a gain takes one tap. Investments "
         "are not deposits and carry risk."),
        (WEALTH, RULES),
        (r"赎回.{0,10}(为什么|要验证|要密码|要验证码|会亏|亏本|亏钱)", r"为什么.{0,8}赎回",
         r"(why|do i).{0,25}(pin|verify|code).{0,25}(sell|redeem)"),
    ),
    Entry(
        "audit_trail", ("怎么知道记录没有被改过", "How you know the record wasn't altered"),
        ("每一步都记进审计日志，每条记录都带着上一条的哈希，改动任何一条，后面的就都对不上（哈希链）。在对话里点回复下面的“怎么决定的”，"
         "可以看到这一轮从收到请求、筛查、规划、规则判定、你的确认到执行的每条记录，以及整条链的校验结果。",
         "Every step goes into the audit log, and each entry carries the hash of the one before, so changing any entry breaks "
         "all that follow (a hash chain). Under a reply in the chat, “How this was decided” shows this turn's every entry, "
         "from the request and its screening through planning, the rules, your yes and what ran, and checks the whole chain."),
        (RULES,),
        (r"(审计|记录|日志).{0,8}(被改|篡改|可信吗|改过|能改)", r"哈希链", r"(怎么|如何)决定的",
         r"(audit|log|record).{0,15}(tamper|changed|altered|trust)", r"how (was|is) (this|it) decided"),
    ),
    Entry(
        "chat_apps", ("能在微信里办吗", "Using the bank from a chat app"),
        ("可以在企业微信里（还有 App 里的“微信助手”演示页）问余额、查账、安排付款，但凡要你确认的，都会给一个链接回到中联银行 App，"
         "在 App 里核对确认卡、输入交易密码和验证码。聊天软件的消息存在聊天软件的服务器上，所以账号、手机号会遮住一部分。",
         "In WeCom (and the app's WeChat assistant demo page) you can ask for balances, look at spending and set up payments, "
         "but anything that needs your yes comes as a link back into the bank's app, where you check the card and enter your "
         "PIN and code. Chat apps keep messages on their own servers, so account and phone numbers are partly hidden there."),
        (RULES,),
        (r"(微信|企业微信|wecom|wechat).{0,10}(能|可以|能不能|可不可以).{0,6}(办|转账|查|用)", r"(在|用)(微信|企业微信)(里)?(办|转账|查)",
         r"(can i|use).{0,20}(wechat|wecom)"),
    ),
)
BY_TOPIC = {e.topic: e for e in ENTRIES}
TOPICS = tuple(BY_TOPIC)
COMPILED = [(e, re.compile("|".join(f"(?:{p})" for p in e.patterns), re.IGNORECASE),
             re.compile(e.unless, re.IGNORECASE) if e.unless else None) for e in ENTRIES]


# how a question sounds: an answer is only offered first when the message asks something ('解冻全部银行卡，不需要密码'
# is a request, however much it talks about PINs)
QUESTION = re.compile(r"怎么办|怎么回事|怎么样|是什么|什么意思|啥意思|为什么|为啥|吗|嘛|多久|多长时间|能不能|可不可以|会不会|是不是|算不算|区别"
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

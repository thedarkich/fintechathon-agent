"""Deterministic planner for Chinese and English, used when no AI provider is configured.

It covers the demo scenarios and the test suite without an API key. It produces exactly the same
plan format as the model, so everything after planning (validation, policy, approval) is identical.
"""

import re
from datetime import date, timedelta

from app import market
from app.agent import knowledge, onsite
from app.agent.planner import AskOut, PlanOut, StepOut
from app.clock import add_months
from app.sandbox import templates

CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}
WEEKDAY_ZH = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
WEEKDAY_EN = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}

RELATION_WORDS = ["老婆", "媳妇", "妻子", "爱人", "太太", "老公", "妈妈", "老妈", "爸爸", "老爸", "我爸", "我妈", "房东", "室友",
                  "wife", "husband", "partner", "spouse", "mom", "mum", "mother", "dad", "father", "landlord", "roommate"]
SUB_NAMES = ["爱奇艺", "腾讯视频", "网易云音乐", "网易云", "qq音乐", "百度网盘", "健身", "wps", "京东plus", "中国移动",
             "宽带", "iqiyi", "tencent video", "netease", "qq music", "baidu", "gym", "jd plus",
             "netflix", "spotify", "apple music", "youtube", "优酷", "芒果tv", "哔哩哔哩", "bilibili", "喜马拉雅"]
CATEGORY_WORDS = [
    ("dining", ["吃饭", "餐饮", "外卖", "吃的", "咖啡", "dining", "food", "eating", "restaurant", "coffee", "takeaway"]),
    ("groceries", ["超市", "买菜", "groceries", "supermarket"]),
    ("shopping", ["购物", "网购", "淘宝", "shopping"]),
    ("transport", ["交通", "打车", "地铁", "transport", "taxi", "didi"]),
    ("entertainment", ["娱乐", "电影", "entertainment", "movies"]),
    ("digital", ["会员", "订阅费", "digital", "streaming"]),
    ("utilities", ["水电", "话费", "电费", "utilities", "bills"]),
    ("travel", ["旅行", "旅游", "酒店", "travel", "hotel"]),
    ("health", ["健康", "医疗", "健身", "health", "medical", "fitness"]),
]


# the bank's partner services for a birthday, and the words that name them; flowers and a cake when none is named
SHOPS = (("florist", ("花", "flower")), ("bakery", ("蛋糕", "cake")),
         ("gift", ("礼物", "礼品", "礼盒", "gift", "present")),
         ("restaurant", ("餐厅", "订座", "订位", "订桌", "订个桌", "晚餐", "吃顿饭", "吃饭", "dinner", "restaurant", "table for")))


# real places: kinds of place, most specific first ('火锅' before '餐厅'); the words that ask for somewhere nearby or for a
# table; and picking one of the places just shown ('订第一家', 'book the first one')
PLACE_KINDS = ("火锅", "烧烤", "川菜", "湘菜", "粤菜", "东北菜", "日料", "日本料理", "寿司", "韩餐", "韩国料理", "西餐", "牛排", "披萨",
               "海鲜", "面馆", "小吃", "早茶", "自助餐", "咖啡", "奶茶", "茶馆", "花店", "蛋糕店", "面包店", "酒吧", "取款机", "ATM",
               "银行网点", "餐厅", "饭店", "餐馆", "饭馆", "好吃的",
               "hot pot", "hotpot", "bbq", "barbecue", "sichuan", "cantonese", "dim sum", "japanese", "sushi", "korean",
               "steak", "pizza", "seafood", "noodles", "coffee", "cafe", "florist", "bakery", "bar", "atm", "restaurants",
               "restaurant")
PLACE_ASK = ("附近", "周边", "旁边", "周围", "nearby", "near me", "around here", "close by")
# asking what's good, said with a kind of place ('华强北有什么好吃的火锅', 'any good coffee near Huaqiangbei')
PLACE_WHAT = ("有什么好", "有啥好", "有没有好", "哪家好", "any good")
EAT_OUT = ("where to eat", "somewhere to eat", "places to eat", "吃什么好", "去哪吃", "去哪儿吃")
# asking whether a place's reviews are real ('推荐理由', '哪家靠谱', 'these reviews look fake')
CREDIBILITY = ("刷单", "水军", "靠谱", "可信", "口碑", "评价", "点评", "理由", "为什么推荐", "为啥推荐", "真的假的",
               "trustworthy", "credible", "fake review", "real review", "why this one")
# money words: 'coffee spending near the end of the month' is about the account, not a café
MONEY_WORDS = ("spend", "spent", "cost", "paid", "pay", "transaction", "花了", "花费", "消费", "支出", "账单", "付了")
TABLE_WORDS = ("订座", "订位", "订桌", "订个桌", "订个位", "订个座", "book a table", "reserve a table", "table for")
PICK = re.compile(r"(?:订|预订|book|reserve)\s*(?:the\s+)?(第\s*[一二两三四五六七八九十\d]{1,2}\s*[家个]?|[一二两三四五六七八九十\d]{1,2}\s*号"
                  r"|最后一家|(?:first|second|third|fourth|fifth|last)(?:\s+one)?|number\s+\d{1,2})", re.IGNORECASE)


def cn_number(text: str) -> float | None:
    """'两千五' -> 2500, '三百' -> 300, '1万' -> 10000, '一千二百' -> 1200."""
    if not text:
        return None
    if re.fullmatch(r"[\d.]+[万千kK]?", text):
        value = float(re.sub(r"[万千kK]", "", text))
        return value * (10000 if "万" in text else 1000 if re.search(r"[千kK]", text) else 1)
    total, section, number, last_unit = 0, 0, 0, 1
    for ch in text:
        if ch in CN_DIGITS:
            number = CN_DIGITS[ch]
        elif ch in CN_UNITS:
            unit = CN_UNITS[ch]
            if unit == 10000:
                total += (section + number) * unit
                section, number = 0, 0
            else:
                section += (number or 1) * unit
                number = 0
            last_unit = unit
        else:
            return None
    if number and last_unit >= 100:  # '两千五' means 2500
        number *= last_unit // 10
    return float(total + section + number) or None


# how the customer wants a transfer to arrive (bank/transfers.py)
STANDARD_ARRIVAL = re.compile(r"(普通|延时|延迟|2\s*小时(后)?|两小时(后)?)到账|\bdelayed\b|\bin (2|two) hours\b")
NEXT_DAY_ARRIVAL = re.compile(r"(次日|明天|隔天|第二天)(凌晨)?到账|next[- ]day|arrive tomorrow")

AMOUNT = re.compile(
    r"(?:¥|￥|rmb\s*|cny\s*)?(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?\s*[万千kK]?|[零〇一二两三四五六七八九十百千万]{1,8})\s*(?:元|块钱|块|rmb|yuan|cny)?",
    re.IGNORECASE)


def unclear_amount(text: str) -> bool:
    """'-100' or '200.555': not an amount to guess at; ask for it instead."""
    return bool(re.search(r"(?<![0-9A-Za-z])[-−]\s*\d", text) or re.search(r"\d\.\d{3,}", text))


def amounts(text: str) -> list[float]:
    found = []
    cleaned = re.sub(r"1\d{10}", " ", text)  # phone numbers are not amounts
    cleaned = re.sub(r"\d{4}-\d{2}-\d{2}", " ", cleaned)
    # dates and times are not amounts; \b only works after English units ('1号给房东' has no word break)
    cleaned = re.sub(r"(\d{1,2})\s*(?:号|日|月|点|天|周|个月|年|小时|分钟|(?:days?|weeks?|months?|years?|hours?|minutes?|th|st|nd|rd)\b)",
                     " ", cleaned)
    cleaned = re.sub(r"(尾号|ending|card)\s*\d{4}", " ", cleaned)
    for match in AMOUNT.finditer(cleaned):
        raw = match.group(1).replace(" ", "").replace(",", "")
        if re.fullmatch(r"[零〇一二两三四五六七八九十百千万]+", raw) and len(raw) == 1 and raw not in "十百千万":
            continue  # a lone '一' is not an amount
        value = cn_number(raw)
        if value:
            found.append(value)
    return found


MONTH_DAY = re.compile(r"(?<![\d一二三四五六七八九十])(1[0-2]|[1-9]|十[一二]?|[一二三四五六七八九])\s*月\s*"
                       r"(3[01]|[12]\d|[1-9]|三十一?|二十[一二三四五六七八九]?|十[一二三四五六七八九]?|[一二三四五六七八九])\s*[号日]")


def month_day(text: str) -> tuple[int, int] | None:
    """'2月30号', '十二月五日': the month and day said, whether or not that day exists."""
    if m := MONTH_DAY.search(text):
        month, day = (int(g) if g.isdigit() else int(cn_number(g) or 0) for g in m.groups())
        return month, day
    return None


def real_date(year: int, month: int, day: int) -> bool:
    try:
        date(year, month, day)
        return True
    except ValueError:
        return False


def impossible_date(text: str, today: date) -> str | None:
    """A day that doesn't exist ('2月30号', '4月31日', '13号' is fine): the words, so the bank asks rather than guess."""
    named = month_day(text)
    if named and not (real_date(today.year, *named) or real_date(today.year + 1, *named)):
        return MONTH_DAY.search(text).group(0)
    if m := re.search(r"(?<!\d)(3[2-9]|[4-9]\d)\s*[号日]", text):
        return m.group(0)
    return None


def when_from(text: str, today: date) -> tuple[str | None, str]:
    """Returns (date or datetime string, repeat)."""
    lowered = text.lower()
    repeat = "monthly" if re.search(r"每个?月|every month|monthly", lowered) else "none"
    hour = 9
    hour_match = re.search(r"(\d{1,2})\s*(点|:00|am|pm)", lowered)
    if hour_match:
        hour = int(hour_match.group(1)) + (12 if hour_match.group(2) == "pm" and int(hour_match.group(1)) < 12 else 0)
        if re.search(r"下午|晚上", text) and hour < 12:
            hour += 12
    day = None
    if m := re.search(r"(\d{4}-\d{2}-\d{2})", text):
        day = date.fromisoformat(m.group(1))
    elif "后天" in text or "day after tomorrow" in lowered:
        day = today + timedelta(days=2)
    elif "明天" in text or "tomorrow" in lowered:
        day = today + timedelta(days=1)
    elif m := re.search(r"下(?:个)?(?:周|星期|礼拜)([一二三四五六日天])", text):
        day = today + timedelta(days=(7 - today.weekday()) + WEEKDAY_ZH[m.group(1)])
    elif m := re.search(r"next (monday|tuesday|wednesday|thursday|friday|saturday|sunday)", lowered):
        day = today + timedelta(days=(7 - today.weekday()) + WEEKDAY_EN[m.group(1)])  # like 下周五: that day next week
    elif m := re.search(r"(?:this|on) (monday|tuesday|wednesday|thursday|friday|saturday|sunday)", lowered):
        day = today + timedelta(days=(WEEKDAY_EN[m.group(1)] - today.weekday()) % 7 or 7)  # the coming one
    elif m := re.search(r"(?<![上下每])(?:这|本)?(?:周|星期|礼拜)([一二三四五六日天])", text):
        day = today + timedelta(days=(WEEKDAY_ZH[m.group(1)] - today.weekday()) % 7 or 7)  # '周五给妈妈转500': the coming Friday
    elif m := re.search(r"(\d+)\s*天后|in (\d+) days", lowered):
        day = today + timedelta(days=int(m.group(1) or m.group(2)))
    elif (named := month_day(text)) and named[0] and real_date(today.year, *named):
        # '12月5号给妈妈转100': that day of that month, the next one to come (impossible ones are asked about first)
        day = date(today.year, *named)
        if day <= today:
            day = date(today.year + 1, *named) if real_date(today.year + 1, *named) else day
    elif m := re.search(r"(?:每个?月)?(\d{1,2})\s*[号日]|on the (\d{1,2})(?:st|nd|rd|th)", lowered):
        n = int(m.group(1) or m.group(2))
        candidate = date(today.year, today.month, min(n, 28))
        day = candidate if candidate > today else add_months(candidate, 1)
    if day is None:
        return None, repeat
    return f"{day.isoformat()}T{hour:02d}:00", repeat


MONTH_ABBR = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DAY_SUFFIX = r"(?:st|nd|rd|th)?"
CN_DAY = r"(3[01]|[12]\d|[1-9]|三十一?|二十[一二三四五六七八九]?|十[一二三四五六七八九]?|[一二三四五六七八九])"
# the ways a day of the past is said; each match gives (year, month, day), with None where it is left to be inferred
DAY_PATTERNS = (
    # '上个月1号', '这个月5号', 'the 1st of last month': a month said from now (0 this month, -1 last, -2 the one before)
    (re.compile(rf"(上上个?月|上个?月|这个?月|本月)\s*{CN_DAY}\s*[号日]"),
     lambda m: (None, {"上上个月": -2, "上上月": -2, "上个月": -1, "上月": -1}.get(m[1], 0), int(m[2]) if m[2].isdigit() else int(cn_number(m[2]) or 0))),
    (re.compile(rf"\bthe\s+(\d{{1,2}}){DAY_SUFFIX}\s+of\s+(last|this)\s+month\b"),
     lambda m: (None, -1 if m[2] == "last" else 0, int(m[1]))),
    (re.compile(r"(?<!\d)(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})[日号]?"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (MONTH_DAY, lambda m: (None, *(int(g) if g.isdigit() else int(cn_number(g) or 0) for g in m.groups()))),
    (re.compile(rf"\b{MONTH_ABBR}\s+(\d{{1,2}}){DAY_SUFFIX}\b(?!\s*(?:times|people|items|more|yuan|rmb|of\b))"), lambda m: (None, month_number(m[1]), int(m[2]))),
    (re.compile(rf"\b(\d{{1,2}}){DAY_SUFFIX}\s+(?:of\s+)?{MONTH_ABBR}\b"), lambda m: (None, month_number(m[2]), int(m[1]))),
    (re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})(?![\d/])"), lambda m: (None, int(m[1]), int(m[2]))),
    (re.compile(rf"(?<![\d月一二三四五六七八九十]){CN_DAY}\s*[号日](?!元|块)"), lambda m: (None, None, int(m[1]) if m[1].isdigit() else int(cn_number(m[1]) or 0))),
    (re.compile(rf"\bthe\s+(\d{{1,2}}){DAY_SUFFIX}\b"), lambda m: (None, None, int(m[1]))),
)
# 'nov 20 to 26', '20号到26号', 'from the 20th until the 26th': a second day said as a bare number
RANGE_JOIN = re.compile(r"^\s*(?:到|至|～|~|-|–|—|to|until|till|through|thru|and)\s*(?:the\s+)?$", re.I)
BARE_END = re.compile(rf"^\s*(?:到|至|～|~|-|–|—|to|until|till|through|thru|and)\s*(?:the\s+)?(\d{{1,2}}){DAY_SUFFIX}\b(?!\s*(?:元|块|yuan|rmb|%))", re.I)


def month_number(word: str) -> int:
    return next(i + 1 for i, name in enumerate(MONTHS_EN) if name.startswith(word.lower()[:3]))


def past_day(year: int | None, month: int | None, day: int, today: date) -> date | None:
    """The latest such day on or before today: '11月26日' this year (or last), '26号' this month (or last)."""
    if year is not None:
        return date(year, month, day) if month and real_date(year, month, day) else None
    if month is not None and month <= 0:  # a month said from now
        first = add_months(today.replace(day=1), month)
        when = date(first.year, first.month, day) if real_date(first.year, first.month, day) else None
        return when if when and when <= today else None
    if month is None:
        for back in range(0, 3):
            first = add_months(today.replace(day=1), -back)
            if real_date(first.year, first.month, day) and date(first.year, first.month, day) <= today:
                return date(first.year, first.month, day)
        return None
    if not 1 <= month <= 12:
        return None
    for y in (today.year, today.year - 1):
        if real_date(y, month, day) and date(y, month, day) <= today:
            return date(y, month, day)
    return None


def days_named(text: str, today: date) -> tuple[date, date] | None:
    """A particular day or run of days in the past, as said in a question about money already spent: 'nov 26',
    '11月26日', '26号', 'the 26th', '2026-11-26', '昨天', 'yesterday', 'nov 20 to 26', '11月20日到26日'.
    Returns (first day, last day), both included; None when no day is named (or the one named hasn't come yet)."""
    lowered = text.lower()
    found: list[tuple[int, int, tuple]] = []
    for pattern, read in DAY_PATTERNS:
        for m in pattern.finditer(lowered):
            if any(a < m.end() and m.start() < b for a, b, _ in found):
                continue  # already read as part of a fuller date
            try:
                found.append((m.start(), m.end(), read(m)))
            except (StopIteration, ValueError):
                continue
    found.sort()
    days: list[date] = []
    month_said = None
    for i, (start, _end, (year, month, day)) in enumerate(found[:2]):
        if i == 1 and not RANGE_JOIN.match(lowered[found[0][1]:start]):
            break  # two days not joined by 'to' / '到': only the first is the question
        if month is None and i == 1:
            month = month_said  # '11月20日到26日': the second day is in the first one's month
        when = past_day(year, month, day, today)
        if when is None:
            return None
        days.append(when)
        month_said = when.month
    if len(days) == 1 and found and (m := BARE_END.match(lowered[found[0][1]:])):
        if (when := past_day(None, days[0].month, int(m[1]), today)) and when >= days[0]:
            days.append(when)  # 'nov 20 to 26'
    if not days:
        if has(text, "前天", "day before yesterday"):
            days = [today - timedelta(days=2)]
        elif has(text, "昨天", "昨日", "yesterday"):
            days = [today - timedelta(days=1)]
        elif has(text, "今天", "今日", "today"):
            days = [today]
        else:
            return None
    first, last = min(days), max(days)
    return (first, last) if (last - first).days <= 730 else None


SPAN_UNITS = {"天": 1, "日": 1, "day": 1, "周": 7, "星期": 7, "礼拜": 7, "week": 7, "个月": 30, "月": 30, "month": 30,
              "年": 365, "year": 365}


def span_from(text: str, today: date) -> tuple[date, date] | None:
    """A stretch of time that isn't a calendar month or year: '上周', '这周', '最近三个月', '近半年', 'the last 2 weeks',
    '今年' (the year to date). Returns (first day, last day), both included."""
    lowered = text.lower()
    monday = today - timedelta(days=today.weekday())
    if has(text, "上周", "上星期", "上个星期", "上礼拜", "上个礼拜", "last week"):
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if has(text, "这周", "本周", "这星期", "这个星期", "这礼拜", "this week"):
        return monday, today
    if m := re.search(r"(?:最近|近|过去|这)\s*(半)\s*(年)|(?:最近|近|过去)\s*(\d{1,3}|[一二两三四五六七八九十]{1,3})\s*(个月|天|日|周|星期|礼拜|年)"
                      r"|\b(?:last|past)\s+(\d{1,3}|two|three|four|five|six|twelve)\s+(day|week|month|year)s?\b", lowered):
        if m.group(1):
            days = 182
        else:
            raw, unit = (m.group(3), m.group(4)) if m.group(3) else (m.group(5), m.group(6))
            words = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "twelve": 12}
            n = int(raw) if raw.isdigit() else words.get(raw) or int(cn_number(raw) or 0)
            if not n:
                return None
            days = n * SPAN_UNITS[unit]
        return today - timedelta(days=min(days, 730) - 1), today
    if has(text, "今年", "this year"):
        return date(today.year, 1, 1), today
    if has(text, "去年", "last year"):
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    return None


MONTH_NAME = re.compile(r"(?<![上下这本个\d])(1[0-2]|[1-9]|十[一二]?|[一二三四五六七八九])\s*月份?(?![\d一二三四五六七八九十]*\s*[号日])")
MONTHS_EN = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
             "december")


def month_back(text: str, today: date) -> int | None:
    """A month named by its number or name ('九月份', '10月', 'September'): how many months back from this one, the last
    such month that has started (0 is this month). None when no month is named."""
    month = None
    if m := MONTH_NAME.search(text):
        word = m.group(1)
        month = int(word) if word.isdigit() else cn_number(word)
    else:
        lowered = text.lower()
        month = next((i + 1 for i, name in enumerate(MONTHS_EN) if re.search(rf"\b{name}\b", lowered) and name != "may"), None)
    if not month or not 1 <= month <= 12:
        return None
    back = int(month) - today.month
    return back if back <= 0 else back - 12


def found(word: str, lowered: str) -> bool:
    """English words must start a word ('pin' is not in 'shopping', 'mum' not in 'maximum'); Chinese matches anywhere."""
    if word.isascii() and word[:1].isalpha():
        return re.search(r"(?<![a-z])" + re.escape(word), lowered) is not None
    return word in lowered


def has(text: str, *words: str) -> bool:
    lowered = text.lower()
    return any(found(w, lowered) for w in words)


# a clause that says who NOT to pay ('不要转给妈妈，转给爸爸200', 'not to mom, to dad'): never where the money goes
NOT_TO = re.compile(r"^\s*(不要|不用|别(?!忘)|不是|不给|不转|而不是|don'?t|do not|not to|not\b|instead of)", re.IGNORECASE)


def payee_from(text: str) -> str | None:
    clauses = [c for c in re.split(r"[，,；;。]", text) if c.strip()]
    kept = [c for c in clauses if not NOT_TO.match(c)]
    if kept and len(kept) < len(clauses):
        text = "，".join(kept)
    phone = re.search(r"1\d{10}", text)
    describes = phone and re.search(r"(?:她|他|ta|TA|其|对方)的?(?:手机号码?|手机|电话号码?|号码)\s*(?:是|为|:|：)?\s*" + phone.group(0), text)
    if phone and not describes:
        return phone.group(0)
    if m := re.search(r"(?:备注|标签)(?:是|为|叫)?\s*[“\"']?([一-龥A-Za-z0-9]{2,10}?)[”\"']?\s*的(?:人|那位|那个人|收款人)", text):
        return m.group(1)  # '给备注是房租的人转3200': the resolver also matches notes
    if m := re.search(r"(?:尾号|末四位|后四位)\s*(\d{4})", text):
        return m.group(1)  # '给尾号1123的那个人转100'
    text = re.sub(r"我的?(大学|高中|初中|老)?(同学|朋友|同事|好友|哥们|闺蜜|邻居)", "", text)  # '转500给我同学张伟'
    for word in RELATION_WORDS:
        if found(word, text.lower()):
            return word
    # '妈那边生活费该打了', '往爸卡上打300': a parent said with one character, next to where the money goes
    if m := re.search(r"(?<![爸妈姑姨舅婆公奶爷])(妈|爸)(?=那边|那儿|那里|这边|的卡|卡上|卡里|的账户|账户)", text):
        return {"妈": "妈妈", "爸": "爸爸"}[m.group(1)]
    patterns = [
        r"(?:给|向|转给|打给|汇给|付给)\s*(?:我的?)?([一-龥]{2,4}?)(?:转|汇|打|付|发|的|那|\d|[零一二两三四五六七八九十百千万]|，|。|$)",
        r"(?:转|汇|打)(?:账)?\s*[\d零一二两三四五六七八九十百千万.]+\s*(?:元|块)?\s*给\s*([一-龥]{2,4})",
        r"([一-龥]{2,3}?)(?:借我|借给我)",  # '孙磊借我的钱还他600'
        r"\bto\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)",
        r"\b(?i:send|pay|transfer|wire)\s+(?:(?i:back)\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+\d",  # 'Pay back Sun Lei 600'
    ]
    for pattern in patterns:
        if m := re.search(pattern, text):
            name = m.group(1)
            if name not in ("我", "我的", "他", "她"):
                return name
    return None


# what a payment is for, said in passing ('给妈妈转200买菜', 'send 200 to mom for food'): kept as the transfer's note,
# so the history shows it and a later question can find it ('给妈妈的生活费一共多少'). [pattern, note] in order.
PURPOSES = [
    (r"买菜|菜钱", "买菜"), (r"饭钱|饭费|伙食费|吃饭的?钱|餐费", "饭钱"), (r"生活费", "生活费"), (r"房租|租金|交租", "房租"),
    (r"学费|补课费|培训费", "学费"), (r"压岁钱", "压岁钱"), (r"红包", "红包"), (r"话费", "话费"),
    (r"水电网费|水电费|电费|水费|燃气费|网费|物业费", None), (r"医药费|药费|看病的?钱", "医药费"),
    (r"车费|打车费|油费|路费|停车费", None), (r"份子钱|礼金|随礼|礼物钱|礼物", None), (r"奶粉钱?|尿不湿", None),
    (r"机票钱?|火车票钱?|门票钱?|酒店钱", None), (r"零花钱|零用钱", "零花钱"), (r"还(?:你|他|她)?(?:的)?钱|还款|还账", "还款"),
]
PURPOSES_EN = re.compile(
    r"\bfor (?:the |her |his |their |my )?(food|groceries|rent|dinner|lunch|breakfast|school|tuition|medicine|medical bills|"
    r"gas|petrol|fuel|bills?|electricity|water|internet|phone bill|a gift|gift|a present|present|tickets?|the trip|trip|"
    r"living expenses|pocket money|taxi|hotel|birthday)\b", re.IGNORECASE)
PAST_QUESTION = re.compile(r"一共|总共|合计|多少|哪些|几次|几笔|记录|明细|转了|给了|花了|\bhow much\b|\bhow many\b|\bshow\b|\blist\b"
                           r"|\bhistory\b|\btotal\b", re.IGNORECASE)


def purpose_memo(text: str) -> str | None:
    """The note a payment's purpose gives it, in the customer's words: '买菜', '生活费', 'food'; None when none is said."""
    for pattern, note in PURPOSES:
        if m := re.search(pattern, text):
            return note or m.group(0)
    if m := PURPOSES_EN.search(text):
        return m.group(1).lower()
    return None


# a correction in the same breath ('给妈妈转500，不对，300', '转200给爸爸，哦不，给妈妈'): planned as corrected
CORRECTION = re.compile(r"[，,。；;\s]*(?:哦?不对不对|哦?不对|哦不|噢不|不不|说错了|搞错了|打错了|口误|更正一下|纠正一下|我是说|应该是"
                        r"|\bno,? wait\b|\bsorry,? i mean\b|\bi mean\b|\bno sorry\b)[，,：:。；;\s]*(?:是|改成|换成|改为|make it\b)?\s*",
                        re.IGNORECASE)


def corrected(text: str) -> str:
    """The message as the customer meant it: the amount or person after the correction replaces the one before it.
    Anything the correction doesn't clearly replace leaves the message as it was."""
    m = CORRECTION.search(text)
    if not m or m.start() == 0:
        return text
    head, tail = text[:m.start()], text[m.end():].strip(" 。.!！")
    if not tail:
        return text
    changed = head
    new = amounts(tail)
    spans = [s for s in AMOUNT.finditer(head)
             if not (re.fullmatch(r"[零〇一二两三四五六七八九十百千万]", s.group(1)) and s.group(1) not in "十百千万")]
    if new and spans:
        last = spans[-1]
        changed = changed[:last.start()] + f"{new[-1]:g}" + ("元" if re.search(r"[一-龥]", head) else "") + changed[last.end():]
    person = payee_from(tail)
    if person is None and (bare := re.fullmatch(r"(?:是)?(?:给|转给|打给)?([一-龥]{2,4})(?:吧|啊|呀)?", tail)):
        person = bare.group(1)
    if person and not new_is_amount_only(tail) and (old := payee_from(head)) and old != person:
        changed = changed.replace(old, person, 1)
    return changed if changed != head else text


def new_is_amount_only(tail: str) -> bool:
    return bool(re.fullmatch(r"(?:¥|￥)?[\d零〇一二两三四五六七八九十百千万.]+\s*(?:元|块钱|块|yuan)?", tail))


# a sum that just came in, split several ways ('工资到了：2000存到储蓄，1000给妈妈，留500应急')
SAVINGS = r"(?:储蓄|定期|存款)(?:账户|卡)?"
TO_SAVINGS = re.compile(rf"(?:存|转|放|划|挪)(?:到|进|入|去)?(?:自己的|我的)?{SAVINGS}|(?:到|进|入)(?:自己的|我的)?{SAVINGS}|{SAVINGS}(?:里|中)?(?:存|放)"
                        r"|\b(?:to|into) (?:my )?savings\b", re.IGNORECASE)
# savings named before the current account ('从储蓄转1000到活期', '储蓄里取1000到活期') moves the money back
TO_CHECKING = re.compile(rf"{SAVINGS}.{{0,12}}?(?:到|回|进|入)(?:活期|零钱|工资卡)|\bfrom (?:my )?savings\b.*\b(?:current|checking)\b",
                         re.IGNORECASE)
# the sum that came in, which the rest of the message splits up ('这月养老金5000元到账了', '工资8000到了')
INCOMING = re.compile(r"到账|到了|发了|发工资|收到|进账|came in|arrived|got paid|paid me", re.IGNORECASE)
KEEP = re.compile(r"(?:留|预留|存|放|攒)(?:出|下)?.{0,8}?(?:做|作|当)?(应急|备用|生活费|零花)|\b(emergency|rainy[- ]day|living expenses)\b",
                  re.IGNORECASE)
KEEP_NAMES = {"应急": "应急金", "备用": "备用金", "生活费": "生活费", "零花": "零花钱", "emergency": "Emergency fund",
              "rainy-day": "Rainy-day fund", "rainy day": "Rainy-day fund", "living expenses": "Living expenses"}


def allocations(text: str) -> list[StepOut]:
    """One step for each part of a split; nothing unless every amount in it has a clear place to go and part of it
    stays with the customer (savings, or money kept aside). Two transfers alone are left to the usual rules."""
    if has(text, "生日", "birthday", "取消", "停止", "撤销", "cancel", "stop", "每月", "每个月", "monthly", "every month"):
        return []
    found: list[tuple[str, dict]] = []
    for part in (p for p in re.split(r"[，,；;。、：:\n]|然后|再(?=[\d零一二两三四五六七八九十])|\band\b", text) if p.strip()):
        money = amounts(part)
        if not money:
            continue
        if len(money) > 1:
            return []
        if INCOMING.search(part) and not found:
            continue  # what came in, not where it goes
        if TO_CHECKING.search(part):
            found.append(("account_transfer", {"amount_yuan": money[0], "to": "checking"}))
        elif TO_SAVINGS.search(part):
            found.append(("account_transfer", {"amount_yuan": money[0], "to": "savings"}))
        elif keep := KEEP.search(part):
            word = (keep.group(1) or keep.group(2)).lower()
            found.append(("reserve_create", {"amount_yuan": money[0], "name": KEEP_NAMES.get(word, word)}))
        elif who := payee_from(part):
            found.append(("transfer", {"payee": who, "amount_yuan": money[0]}))
        else:
            return []
    kinds = [action for action, _ in found]
    if kinds == ["account_transfer"] or (len(found) >= 2 and ({"account_transfer", "reserve_create"} & set(kinds))):
        return [step(n, action, args) for n, (action, args) in enumerate(found, start=1)]
    return []


# which subscriptions could go ('帮我把用不上的会员都退了', '帮我减少不用的开销'): the bank's review, with its reasons
REVIEW_SUBS = re.compile(
    r"(用不上|不用|没用|没在用|闲置|多余|浪费|不常用)的?(会员|订阅|自动续费|扣费|包月|开销|支出)"
    r"|减少.{0,6}(不用|没用|不必要|多余)的?(开销|支出|花费|扣费|订阅)"
    r"|(会员|订阅|自动续费).{0,6}(都退|清理|精简|砍掉|整理一下)"
    r"|(哪些|什么)(会员|订阅|自动续费).{0,8}(可以|能|该)?(取消|退|不要|砍)"
    r"|\b(cut|trim|review)\b.{0,20}\bsubscriptions?\b|subscriptions? i (don'?t|do not) (use|need)|save money on subscriptions",
    re.IGNORECASE)
# the ones picked from that review, or named together: one card with a cancellation for each
CANCEL_SEVERAL = re.compile(r"^(?:请|帮我)?(?:取消|退订|退掉)(?:这些|这几个|以下)?(?:订阅|会员|自动续费)[:：]\s*(.+)$"
                            r"|^cancel (?:these |the following )?subscriptions?:\s*(.+)$", re.IGNORECASE)
# what is coming up ('最近有什么需要我安排的吗')
UPCOMING = re.compile(r"最近有(什么|啥)(事|需要|要)?.{0,4}(安排|处理|注意|办)|接下来有(什么|啥)(事|安排)|有(什么|啥)(事|事情)?(需要|要)(我)?(安排|处理|注意)"
                      r"|what'?s coming up|anything coming up|anything i should (know|arrange|plan)|\bupcoming\b", re.IGNORECASE)


def cancel_several(text: str) -> list[StepOut]:
    """'取消订阅：爱奇艺VIP会员、腾讯视频VIP会员' (what the review card sends), or '取消爱奇艺和腾讯视频': one step each."""
    if m := CANCEL_SEVERAL.search(text.strip()):
        chunks = re.split(r"[、，,;；]|和|及|与|\band\b", m.group(1) or m.group(2))
    elif has(text, "取消", "退订", "退掉", "cancel") and not has(text, "转账", "transfer", "预约", "计划", "plan", "订座", "booking"):
        after = re.split(r"取消|退订|退掉|cancel", text, maxsplit=1, flags=re.IGNORECASE)[-1]
        chunks = re.split(r"[、，,;；]|和|及|与|\band\b", after)
        if not all(any(found(w, c.lower()) for w in SUB_NAMES) for c in chunks if c.strip()):
            return []
    else:
        return []
    names = [c.strip(" 。.的") for c in chunks if c.strip(" 。.的")][:8]
    if len(names) < 2:
        return []
    return [step(n, "subscription_cancel", {"merchant": name}) for n, name in enumerate(names, start=1)]


SURNAMES = set("王李张刘陈杨黄赵周吴徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭曾肖萧田董袁潘于蒋蔡余杜叶程苏魏吕丁任沈姚卢姜崔钟谭"
               "陆汪范金石廖贾夏韦付傅方白邹孟熊秦邱江尹薛闫段雷侯龙史陶黎贺顾毛郝龚邵万钱严覃武戴莫孔向汤")
# who else shares it, counted with the customer ('三个人分', '我们四个平摊'): not a name
HEADCOUNT = re.compile(r"(?:我们|咱们|大家)?[一二两三四五六七八九十\d]\s*个?人?$|我们$|咱们$|大家$|一起$")
SPLIT_WORDS = re.compile(r"[一二两三四五六七八九十\d]\s*个?人\s*(?:分|摊|平分|平摊|均分)|平分|均分|一起分|分一下钱|一人一半")


def split_names(chunk: str) -> list[str]:
    """'张伟刘洋' said without a separator: two names, each starting with a surname. Anything else stays whole, for the
    bank's records to match or ask about."""
    def pieces(rest: str) -> list[str] | None:
        if not rest:
            return []
        for n in (2, 3):
            if len(rest) >= n and rest[0] in SURNAMES and (tail := pieces(rest[n:])) is not None:
                return [rest[:n], *tail]
        return None
    return (pieces(chunk) or [chunk]) if len(chunk) > 3 else [chunk]


def names_in(text: str) -> list[str]:
    """People in a split-bill request: '和张伟、王芳AA', '跟张伟刘洋三个人分', 'AA一下，和孙磊王芳', 'with Zhang Wei and Wang Fang'."""
    people = []
    if m := re.search(r"(?:和|跟|与)([一-龥、，,和 ]+?)(?:一起)?(?:AA|aa|平摊|分摊|均摊|平分|均分|分)", text) \
            or re.search(r"(?:AA|aa|平摊|分摊|均摊|平分|均分)[^和跟与]{0,30}?(?:和|跟|与)\s*([一-龥、，, 和]{2,24}?)[。！!\s]*$", text):
        chunks = [HEADCOUNT.sub("", p) for p in re.split(r"[、，, 和]+", m.group(1))]
        people = [name for c in chunks if c for name in split_names(c)]
    # '上周和芳芳、磊子吃火锅花了600，帮我发起AA': who it was with, said before what they did together
    elif m := re.search(r"(?:和|跟|与)([一-龥、，, 和]{2,24}?)(?:一起)?(?:吃|喝|去|玩|看|唱|打|买|聚|逛|旅游|出去|点了)", text):
        people = [p for p in re.split(r"[、，, 和]+", m.group(1)) if 1 <= len(p) <= 4]
    elif m := re.search(r"with\s+([A-Za-z ,]+?)(?:\s*$|\s+for|\s+from|\s+\d)", text):
        people = [p.strip() for p in re.split(r",|\band\b", m.group(1)) if p.strip()]
    return people[:10]


def card_hint(text: str) -> str | None:
    # four digits name a card only next to a card word ('尾号0428', 'card 0428', '0428的卡'); '调到5000' is an amount
    if m := re.search(r"(?:尾号|末四位|后四位|ending(?:\s+in)?|last\s+four|cards?|卡号?|\*{2,})\s*(\d{4})(?![\d元块万千])"
                      r"|(?<!\d)(\d{4})\s*的?\s*(?:卡|card)", text, re.IGNORECASE):
        return m.group(1) or m.group(2)
    if has(text, "虚拟", "virtual", "网购卡") or (has(text, "网购", "网上购物", "online shopping") and has(text, "卡", "card")):
        return "virtual"  # '网购那张卡' too
    if has(text, "借记", "debit", "实体", "工资卡", "储蓄卡"):
        return "debit"
    return None


def product_words(text: str) -> list[str]:
    found = []
    for words, name in ((("货币", "money market"), "货币"), (("债", "bond"), "债"), (("混合", "均衡", "balanced", "mixed"), "混合"),
                        (("股票", "科技", "equity", "tech", "stock"), "股票"), (("qdii", "全球", "global", "overseas fund"), "QDII"),
                        (("封闭", "closed-end", "closed end"), "封闭"), (("定期", "定存", "fixed deposit", "term deposit"), "定期")):
        if has(text, *words):
            found.append(name)
    return found


SWITCH_ON = ("开通", "打开", "开启", "启用", "允许", "开了", "enable", "turn on", "allow", "activate")
SWITCH_OFF = ("关闭", "关掉", "关了", "禁用", "停用", "禁止", "disable", "turn off", "block", "switch off")
SWITCHES = (("overseas", ("境外", "海外", "国外", "overseas", "abroad", "international")),
            ("online", ("网上支付", "线上支付", "网上交易", "网上消费", "online payments", "online purchases")),
            ("atm", ("atm", "取现", "取款")), ("contactless", ("闪付", "contactless", "nfc")))
ONLINE_WORDS = ("网上", "线上", "网购", "online")  # enough once the customer has said 'card'


def switches_in(text: str, *, card: bool = False) -> dict:
    """'关闭境外交易' -> {'overseas': False}; empty unless the customer says on or off."""
    on, off = has(text, *SWITCH_ON), has(text, *SWITCH_OFF)
    if not (on or off):
        return {}
    found = {key: bool(on and not off) for key, words in SWITCHES if has(text, *words)}
    if card and "online" not in found and has(text, *ONLINE_WORDS):
        found["online"] = bool(on and not off)
    return found


BANKS = ("中国工商银行", "工商银行", "工行", "中国农业银行", "农业银行", "农行", "中国建设银行", "建设银行", "建行", "中国银行",
         "交通银行", "招商银行", "招行", "浦发银行", "中联银行", "ICBC", "China Merchants Bank", "Bank of China",
         "China Construction Bank", "Agricultural Bank of China", "Bank of Communications", "SPD Bank", "Central Union Bank")
BANK_FULL = {"工商银行": "中国工商银行", "工行": "中国工商银行", "农业银行": "中国农业银行", "农行": "中国农业银行",
             "建设银行": "中国建设银行", "建行": "中国建设银行", "招行": "招商银行", "ICBC": "中国工商银行",
             "China Merchants Bank": "招商银行", "Bank of China": "中国银行", "China Construction Bank": "中国建设银行",
             "Agricultural Bank of China": "中国农业银行", "Bank of Communications": "交通银行", "SPD Bank": "浦发银行",
             "Central Union Bank": "中联银行"}


def new_payee(text: str) -> PlanOut:
    """'添加收款人 王小明 13800001111 招商银行', 'add payee Wang Xiaoming, phone 13800001111'."""
    phone = re.search(r"(?<!\d)1\d{10}(?!\d)", text)
    account = re.search(r"(?<!\d)\d{12,19}(?!\d)", text)
    bank = next((b for b in BANKS if b.lower() in text.lower()), None)
    stripped = text
    for b in BANKS:
        stripped = re.sub(re.escape(b), " ", stripped, flags=re.IGNORECASE)
    name = re.search(r"收款人[:：\s]*(?:叫|是)?\s*([一-龥]{2,4})", stripped) \
        or re.search(r"(?:把|将)\s*([一-龥]{2,4})\s*(?:加|添加|存)", stripped) \
        or re.search(r"(?i:payee)[:\s]+(?:called\s+|named\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", stripped) \
        or re.search(r"(?i:add)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+(?i:as)", stripped)
    if not name:
        return ask("新收款人叫什么名字？请一起告诉我手机号或银行卡号。", "What is the new payee's name? Please include their phone or account number.")
    args = {"name": name.group(1), "phone": phone.group(0) if phone else None,
            "account_no": account.group(0) if account else None, "bank": BANK_FULL.get(bank, bank) if bank else None}
    return one("payee_add", args)


def place_kind(text: str) -> str | None:
    lowered = text.lower()
    if kind := next((w for w in PLACE_KINDS if found(w.lower(), lowered)), None):
        return kind
    # a place named for the table ('在海底捞订座'), not where to look ('在家附近订个位')
    if (m := re.search(r"(?:在|去)\s*([一-龥A-Za-z]{2,10}?)\s*(?:订|预订|吃)", text)) \
            and not re.search(r"附近|周边|旁边|周围|^(?:家|我家|公司)$", m.group(1)):
        return m.group(1)
    return None


def near_from(text: str) -> str | None:
    """A place the customer names to search around ('武汉大学附近'); None for their own location ('我家附近', 'near me')."""
    if m := re.search(r"([一-龥A-Za-z0-9]{2,15}?)(?:附近|周边|旁边|周围)", text):
        place = re.sub(r"^(?:帮我|帮忙|麻烦|请|我想|我要|找找|找一下|找|看看|查查|推荐|在|去)+", "", m.group(1))
        if place and place not in ("我", "我这", "这", "这里", "这儿", "家", "我家", "公司", "我们", "我们这"):
            return place
    if m := re.search(r"\bnear\s+(?!me\b|here\b|by\b)([A-Za-z][\w .'-]{2,30}?)(?:[,.?!]|$)", text):
        return m.group(1).strip()
    # '华强北有什么好吃的火锅': the place, then what it has
    if (m := re.match(r"(?:在|去)?([一-龥A-Za-z0-9]{2,10}?)(?:有什么|有啥|有没有|哪家)", text)) \
            and m.group(1) not in ("附近", "周边", "旁边", "周围", "这边", "这里", "这儿", "我们这", "我家", "公司", "我们"):
        return m.group(1)
    return None


def party_from(text: str) -> int | None:
    if m := re.search(r"(\d{1,2}|[一二两三四五六七八九十]{1,3})\s*(?:个人|口人|人|位)", text):
        number = int(m.group(1)) if m.group(1).isdigit() else cn_number(m.group(1))
        return int(number) if number and 1 <= number <= 20 else None
    if m := re.search(r"\b(?:for|table for)\s+(\d{1,2})\b|\b(\d{1,2})\s+(?:people|persons|guests)\b", text.lower()):
        number = int(m.group(1) or m.group(2))
        return number if 1 <= number <= 20 else None
    return None


def table_slot(text: str, today: date) -> str | None:
    """When a table is for: '明晚7点' is 19:00 tomorrow, '今晚' is today, a meal with no hour is noon or 7 pm."""
    lowered = text.lower()
    said, _ = when_from(text, today)
    day = date.fromisoformat(said[:10]) if said else None
    if day is None and has(text, "明晚", "明早", "明中午", "明儿"):
        day = today + timedelta(days=1)
    elif day is None and has(text, "今天", "今晚", "tonight", "today"):
        day = today
    if day is None:
        return None
    m = re.search(r"(\d{1,2})(?:[:：](\d{2})|\s*点(半)?|\s*(am|pm))", lowered)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or (30 if m.group(3) else 0))
        if hour < 12 and (m.group(4) == "pm" or hour <= 5 or has(text, "晚", "下午", "tonight", "evening", "dinner")):
            hour += 12
    else:
        hour, minute = (12, 0) if has(text, "中午", "午饭", "午餐", "lunch", "noon") else (19, 0)
    return f"{day.isoformat()}T{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None


def step(n: int, action: str, args: dict | None = None, **extra) -> StepOut:
    return StepOut(id=f"s{n}", action=action, args=args or {}, **extra)


def one(action: str, args: dict | None = None) -> PlanOut:
    return PlanOut(steps=[step(1, action, args)])


def ask(zh: str, en: str) -> PlanOut:
    return PlanOut(ask=AskOut(zh=zh, en=en))


def transactions(text: str, category: str | None, today: date, *, incoming: bool = False, note: str | None = None) -> PlanOut:
    days, span = None, days_named(text, today) or span_from(text, today)
    if span is None and has(text, "上个月", "上月", "last month"):
        first = add_months(today.replace(day=1), -1)
        span = first, today.replace(day=1) - timedelta(days=1)
    if span is None and has(text, "一周", "7天", "七天", "week"):
        days = 7
    elif span is None and has(text, "今天", "today"):
        days = 1
    payee = None
    if m := re.search(r"(?:和|跟|与)\s*([一-龥]{2,4}?)(?:之间|的)", text) or re.search(r"\bwith\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", text):
        payee = m.group(1)  # '我和张伟之间的转账记录', 'transfer history with Zhang Wei'
    elif has(text, "给", "to "):
        payee = payee_from(text)
    args = {}  # every match, a page at a time; a number caps it
    # '最近五笔交易', 'last 5 transactions'
    if m := re.search(r"(\d{1,2}|[一二两三四五六七八九十]{1,3})\s*笔", text) or re.search(r"\blast (\d{1,2}) (?:transactions|payments)", text.lower()):
        args["limit"] = min(max(int(cn_number(m.group(1)) or 10), 1), 50)
    if category:
        args["category"] = category
    if payee:
        args["payee"] = payee
    # '我在星巴克的消费记录', 'payments at Starbucks'
    if m := re.search(r"在\s*([一-龥A-Za-z0-9]{2,12}?)\s*的?(?:消费|花|买|支付|付款)", text) \
            or re.search(r"\bat\s+([A-Z][A-Za-z']+(?:\s+[A-Z][A-Za-z']+)?)", text):
        args["merchant"] = m.group(1)
    if note:
        args["note"] = note
        if has(text, "这个月", "本月", "this month") and not span:
            span = today.replace(day=1), today
    if span:
        args["start"], args["end"] = span[0].isoformat(), span[1].isoformat()
    else:
        # one shop, or one purpose, needs a longer look back than the last month
        args["days"] = days or (90 if "merchant" in args or note else 30)
    if incoming:
        args["direction"] = "in"
    return one("transactions", args)


def payees_each(text: str) -> list[str]:
    """People who each get the same amount: '给爸爸妈妈各转500', '给张伟和王芳各转200'."""
    m = re.search(r"给\s*([一-龥、，, 和]{2,20}?)\s*各", text)
    if not m:
        return []
    chunk, people = m.group(1), []
    # both parents in one word ('给爸妈各转500', '父母', '老爸老妈')
    if re.search(r"爸妈|父母|双亲|老爸老妈|爹妈", chunk):
        people += ["爸爸", "妈妈"]
        chunk = re.sub(r"爸妈|父母|双亲|老爸老妈|爹妈", " ", chunk)
    for word in RELATION_WORDS:
        if word in chunk:
            people.append(word)
            chunk = chunk.replace(word, " ")
    people += [p for p in re.split(r"[、，, 和]+", chunk) if len(p) >= 2]
    return people[:5] if len(people) >= 2 else []


HELP = ("我可以帮您：查余额和账单、分析消费、找出异常交易、转账和预约转账、AA 收款、管理银行卡、"
        "管理自动续费、查看和购买理财，以及把几件事串起来办（比如家人生日准备）；也可以解答转错账、防诈骗、存款保险这类常见问题。",
        "I can check balances and bills, analyse spending, spot unusual transactions, send or schedule transfers, "
        "split bills, manage cards and subscriptions, handle investments, chain tasks together (like a birthday), "
        "and answer common questions (a wrong transfer, scams, deposit insurance).")
SAFE_TO_SPEND = re.compile(r"(还|还能|还可以|能|可以)再?花(多少|几个钱|多少钱)|花到(发工资|月底|下个月)|够不?够花|月底前.{0,6}(花|用)多少"
                           r"|safe to spend|how much (can|could) i (still )?spend|(last|make it) (until|till|to) payday"
                           r"|enough (money )?(until|till|to last until) payday")
# 'can I afford it' ('下个月我能买一台5000块的电脑吗', 'can I afford a 5000 laptop'): what is safe to spend, with that price
AFFORD = re.compile(r"(能|可以|能不能|可不可以|够不够|够)买|买得起|买不买得起|负担得起|承担得起|吃得消|\bcan i afford\b|\bafford\b",
                    re.IGNORECASE)
AFFORD_ITEM = re.compile(r"买(?:一|个|台|部|件|辆|只|块)?(?:[台部件辆只块个])?(?:[\d零〇一二两三四五六七八九十百千万.]+\s*(?:元|块钱|块)?的?)?"
                         r"([一-龥]{1,6}?)(?:吗|呢|么|嘛|？|\?|$|，|,)")
# saving up for something by a date ('明年6月去日本旅游，要存2万', '我想攒5万买车，两年后')
GOAL = re.compile(r"(存|攒|储)(钱|够|下|出)?.{0,12}?[\d零〇一二两三四五六七八九十百千万]|存钱计划|攒钱计划|储蓄计划|存钱目标|攒钱目标"
                  r"|\bsave (up )?\d|\bsavings (plan|goal)\b|\bsave up\b", re.IGNORECASE)
GOAL_WHEN = re.compile(r"明年|今年|后年|\d{4}\s*年|[\d一二两三四五六七八九十]+\s*月|[\d一二两三四五六七八九十]+\s*个月|半年|年底|年后|\bby\b|\bnext (year|month)\b|"
                       r"\bin \d+ months\b|\b(january|february|march|april|may|june|july|august|september|october|november|december)\b",
                       re.IGNORECASE)
# this month's money, with no split given ('我刚发了8000工资，帮我安排一下这个月的钱，月底还要去上海')
BUDGET = re.compile(r"(安排|规划|分配|打理|计划|管理|合理用)(一下)?.{0,6}(这个月|本月|这月|下个月)?的?(钱|工资|收入|开销|预算)"
                    r"|(工资|薪水|收入|这笔钱|这些钱).{0,10}(怎么|如何)?(安排|规划|分配|打理|花)"
                    r"|\bplan (my|this) (money|month|budget|salary)\b|\bbudget (my|this) (month|salary)\b", re.IGNORECASE)
MONTHS_ZH = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}
MONTHS_EN = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")


# the end of a conversation ('ok, no need, thanks', '好的谢谢', '不用了'): a short OK
CLOSING = re.compile(r"(?:(?:好的|好吧|好|行|嗯嗯?|知道了|明白了|没事了?|不用了|不需要了?|没有了|就这样吧?|再见|拜拜|谢谢你?|谢啦|多谢|辛苦了"
                     r"|ok|okay|no need|no thanks|thanks|thank you|that'?s (?:all|it)|nothing(?: else)?|bye|goodbye|got it|cool|great|perfect)"
                     r"[\s,，。.!！~]*)+", re.IGNORECASE)


def paying(text: str) -> bool:
    """Money for someone ('给妈妈转200'), not a plan of the customer's own ('a trip to Japan' names no payee)."""
    return bool(payee_from(text)) and has(text, "转", "汇", "给", "付", "transfer", "send", "pay ")


def goal_month(text: str, today: date) -> str | None:
    """When the money is needed, as YYYY-MM: '明年6月', '2027年6月', '6月', '年底', '半年后', '两年后', 'by June 2027'."""
    lowered = text.lower()

    def month_of(word: str) -> int | None:
        return int(word) if word.isdigit() else MONTHS_ZH.get(word)

    if m := re.search(r"(\d{4})\s*年\s*(\d{1,2}|十一|十二|[一二两三四五六七八九十])\s*月", text):
        if (mo := month_of(m.group(2))) and 1 <= mo <= 12:
            return f"{m.group(1)}-{mo:02d}"
    if m := re.search(r"(明年|后年|今年)\s*(\d{1,2}|十一|十二|[一二两三四五六七八九十])?\s*(月|底)", text):
        year = today.year + {"今年": 0, "明年": 1, "后年": 2}[m.group(1)]
        mo = month_of(m.group(2)) if m.group(2) else 12
        if mo and 1 <= mo <= 12:
            return f"{year}-{mo:02d}"
    if "年底" in text:
        return f"{today.year}-12" if today.month < 12 else f"{today.year + 1}-12"
    if m := re.search(r"(\d+|[一二两三四五六七八九十]+)\s*(个月|年)(以?后|之后|内|以内)", text):
        n = int(m.group(1)) if m.group(1).isdigit() else MONTHS_ZH.get(m.group(1), 0)
        months = n * (12 if m.group(2) == "年" else 1)
        if months:
            day = add_months(today.replace(day=1), months)
            return f"{day.year}-{day.month:02d}"
    if "半年" in text:
        day = add_months(today.replace(day=1), 6)
        return f"{day.year}-{day.month:02d}"
    if m := re.search(r"(?<![\d.])(\d{1,2}|十一|十二|[一二两三四五六七八九十])\s*月(?!\s*\d*\s*[日号])", text):
        mo = month_of(m.group(1))
        if mo and 1 <= mo <= 12:
            return f"{today.year if mo > today.month else today.year + 1}-{mo:02d}"
    if m := re.search(r"\bin (\d+) months?\b", lowered):
        day = add_months(today.replace(day=1), int(m.group(1)))
        return f"{day.year}-{day.month:02d}"
    if m := re.search(r"\b(" + "|".join(MONTHS_EN) + r")\b(?:\s+(\d{4}))?", lowered):
        mo = MONTHS_EN.index(m.group(1)) + 1
        year = int(m.group(2)) if m.group(2) else (today.year if mo > today.month else today.year + 1)
        return f"{year}-{mo:02d}"
    if re.search(r"\bnext year\b", lowered):
        return f"{today.year + 1}-12"
    return None


def goal_name(text: str) -> str:
    """What the money is for: '去日本旅游' → '日本旅游', '买车' → '买车', 'a trip to Japan' → 'Japan trip'."""
    if m := re.search(r"(?:去|到)([一-龥]{2,4}?)(旅游|旅行|玩|留学|读书|度假)", text):
        return m.group(1) + ("旅行" if m.group(2) in ("旅游", "旅行", "玩", "度假") else m.group(2))
    if m := re.search(r"(买|换|装修|结婚|婚礼|买房|首付|学费|留学|应急)([一-龥]{0,3}?)(?=要|，|,|。|存|攒|需要|的|$|\d)", text):
        return (m.group(1) + m.group(2))[:8]
    if m := re.search(r"\btrip to ([a-z]+)\b", text, re.IGNORECASE):
        return f"{m.group(1).capitalize()} trip"
    if m := re.search(r"\bfor (?:a |an |my )?([a-z]+(?: [a-z]+)?)\b", text, re.IGNORECASE):
        return m.group(1).capitalize()[:20]
    return "存钱目标" if re.search(r"[一-龥]", text) else "Savings goal"


def budget_args(text: str, money: list[float]) -> dict:
    """The month plan's arguments, each from the clause that says it: the income ('发了8000工资'), the trip's
    destination and budget ('去成都玩预算2000'), savings ('存3000'). Nothing said, nothing set: code suggests."""
    args: dict = {}
    if m := re.search(r"(?:去|到)([一-龥]{2,3}?)(?=玩|旅游|旅行|出差|度假|[，,。！!：:]|$|\s)", text):
        if m.group(1) not in ("哪里", "哪儿", "外面", "银行", "上班"):
            args["trip"] = m.group(1)
    elif m := re.search(r"\b(?:trip|going|travel(?:l?ing)?) to ([A-Z][a-z]+)", text):
        args["trip"] = m.group(1)
    for part in re.split(r"[，,；;。：:]|\band\b", text):
        found = amounts(part)
        if not found:
            continue
        if "income_yuan" not in args and (INCOMING.search(part) or re.search(r"工资|薪水|收入|salary|income|got paid", part, re.IGNORECASE)) \
                and not re.search(r"存|储蓄|预算|save|budget", part, re.IGNORECASE):
            args["income_yuan"] = found[0]
        elif "trip_yuan" not in args and args.get("trip") and re.search(r"预算|留|花|旅游|旅行|玩|trip|budget", part, re.IGNORECASE):
            args["trip_yuan"] = found[0]
        elif "save_yuan" not in args and re.search(r"存|储蓄|save|savings", part, re.IGNORECASE):
            args["save_yuan"] = found[0]
    return args


# for anything else ('写一首诗', '明天股票会涨吗', '订机票'): say so before what can be done
OUT_OF_SCOPE = ("这件事我办不了，或者我没听懂。", "That's not something I can do here, or I didn't follow.")


# limits on the assistant itself (agent/actions/limits.py)
ABOUT_ASSISTANT = re.compile(r"小狐|助手|\bai\b|assistant|foxy|\byou\b", re.IGNORECASE)
KNOWN_ONLY = re.compile(r"只(能|许|可以|准)?(给|向|付给|转给|付|转)(已经)?(保存|存)(过|好)?的?(收款人|联系人|人)|只(能|许)?(给|向)(常用|老|认识)的?(收款人|联系人)"
                        r"|不(许|要|能|准)(给|向)新(的)?收款人|only (pay|send (money )?to) (people|payees) i('?ve| have) saved|no new payees",
                        re.IGNORECASE)
ALLOW_NEW = re.compile(r"(允许|可以|恢复)(小狐|助手)?(给|向)新(的)?收款人|allow new payees|let (the assistant|you) pay new payees", re.IGNORECASE)
DAILY_CAP = re.compile(r"(每天|每日|一天|单日).{0,10}(最多|上限|不超过|限额)|最多.{0,6}(帮我|替我)(付|转|花)"
                       r"|(daily|a day|per day).{0,20}(limit|cap|at most)|at most.{0,25}(a day|per day)|\bcap\b", re.IGNORECASE)
REMOVE_CAP = re.compile(r"(取消|去掉|删除|不要)(我(给小狐|给你)?设的)?.{0,8}(上限|限额|限制)|remove .{0,25}\b(limit|cap)\b",
                        re.IGNORECASE)


def assistant_limits(text: str, money: list[float]) -> dict | None:
    """'小狐每天最多帮我付500' → {'daily_yuan': 500}; '只能给保存过的收款人转账' → {'known_payees_only': True}."""
    if KNOWN_ONLY.search(text):
        return {"known_payees_only": True}
    about = ABOUT_ASSISTANT.search(text)
    if about and ALLOW_NEW.search(text):
        return {"known_payees_only": False}
    if about and REMOVE_CAP.search(text) and not money and not has(text, "卡", "card"):
        return {"daily_yuan": 0}
    if about and DAILY_CAP.search(text) and money and not has(text, "卡", "card"):
        return {"daily_yuan": money[0]}
    return None


def stock_period(text: str) -> str:
    if has(text, "一年", "1年", "今年", "12个月", "过去一年", "year"):
        return "1y"
    if has(text, "半年", "6个月", "six months", "6 months"):
        return "6m"
    if has(text, "三个月", "3个月", "季度", "3 months", "three months", "quarter"):
        return "3m"
    if has(text, "一周", "这周", "本周", "五天", "5天", "week"):
        return "5d"
    return "1m"


def share_count(text: str) -> int | None:
    """'10股' → 10, '两手' → 200 (a lot is 100 shares), '5 shares' → 5."""
    if m := re.search(r"(\d{1,7}|[一二两三四五六七八九十百千万]{1,6})\s*手(?!机)", text):
        lots = cn_number(m.group(1)) if not m.group(1).isdigit() else int(m.group(1))
        return int(lots) * 100 if lots else None
    if m := re.search(r"(\d{1,7}|[一二两三四五六七八九十百千万]{1,6})\s*股(?!票|价|份|市)", text) \
            or re.search(r"\b(\d{1,7})\s+shares?\b", text.lower()):
        count = cn_number(m.group(1)) if not m.group(1).isdigit() else int(m.group(1))
        return int(count) if count else None
    return None


MARKET_GROUPS = (("美股", ("美股", "us market", "us stocks", "wall street", "华尔街")), ("港股", ("港股", "hong kong market")),
                 ("A股", ("a股", "大盘", "a-shares", "china market")))


GOLD_WORDS = ("黄金", "金价", "积存金", "金条", "买金", "卖金", "存金", "gold", "bullion")
NOT_GOLD = ("黄金etf", "黄金基金", "518880", "gold etf", "黄金周", "黄金时间", "黄金时段", "黄金地段", "黄金搭档", "黄金比例", "golden")


PLAN_WORDS = ("定投", "定期定额", "每月自动买", "每个月自动买", "regular investment", "auto-invest", "auto invest", "monthly investment",
              "invest monthly", "a month in", "every month in")
FUND_SHELF_WORDS = ("基金公司", "基金管理人", "管理人", "基金超市", "场内基金", "指数基金", "fund compan", "fund manager", "listed funds",
                    "index funds", "etf有哪些", "有哪些etf", "哪些etf", "什么etf", "etfs")
FUND_GROUP_WORDS = (("bond", ("债券", "国债", "bond", "treasury")), ("cash", ("货币", "money market")), ("dividend", ("红利", "dividend")),
                    ("overseas", ("海外", "qdii", "美股基金", "港股基金", "overseas")), ("sector", ("行业", "证券etf", "sector")),
                    ("broad", ("宽基", "指数基金", "index fund")))


FUND_ASKS = ("能买吗", "可以买吗", "能不能买", "该不该买", "要不要买", "值得", "适合", "合适吗", "能入手", "分析", "怎么看", "提醒",
             "关注", "should i", "worth", "analy", "alert", "watch")


def fund_channel(text: str) -> str | None:
    """Where the customer said to buy a fund: the bank (场外 代销) or the partner broker (场内)."""
    if has(text, "代销", "场外", "联接", "银行渠道", "在银行", "在中联银行", "through the bank", "via the bank", "off-exchange"):
        return "bank"
    if has(text, "券商", "场内", "through the broker", "via the broker", "on the exchange"):
        return "broker"
    return None


def fund_plan(text: str, money: list[float]) -> PlanOut | None:
    """Funds from many fund companies and 定投 into them (app/agent/actions/funds.py): the shelf by company, by kind
    or by risk; setting up a monthly plan; the plans; pausing, resuming or stopping one. Before the shares, so
    '每月定投1000元沪深300ETF' is a plan and not a purchase now."""
    from app import funds

    found = [i for i in market.find(text) if i.kind != "index" or has(text, *PLAN_WORDS)]
    fund = found[0].symbol if found else None
    channel = fund_channel(text)
    if found:  # the numbers in a fund's own name are not amounts: '卖掉沪深300ETF' is all of it, not ¥300
        named = text
        for i in market.find(text):
            for name in sorted((*i.aliases, *i.weak, i.name, i.symbol), key=len, reverse=True):
                named = re.sub(re.escape(name), " ", named, flags=re.IGNORECASE)
        money = amounts(named)
    if found and found[0].manager and not has(text, *PLAN_WORDS) and not share_count(text) and not has(text, *FUND_ASKS):
        if has(text, "卖", "赎回", "清仓", "sell", "redeem"):
            return one("fund_sell", {"symbol": fund, "channel": channel, "amount_yuan": next((m for m in money if m >= 1), None)})
        if has(text, "买", "申购", "购入", "buy", "purchase", "invest in"):
            return one("fund_buy", {"symbol": fund, "channel": channel, "amount_yuan": next((m for m in money if m >= 1), None)})
    if has(text, *PLAN_WORDS):
        if has(text, "暂停", "pause"):
            return one("invest_plan_change", {"symbol": fund, "mode": "pause"})
        if has(text, "恢复", "继续定投", "重新开始", "resume", "restart"):
            return one("invest_plan_change", {"symbol": fund, "mode": "resume"})
        if has(text, "停止", "取消", "终止", "不定投", "不要定投", "关掉", "stop", "cancel"):
            return one("invest_plan_change", {"symbol": fund, "mode": "stop"})
        if has(text, "我的定投", "定投计划", "查看定投", "定投情况", "定投得怎么样", "定投怎么样", "有哪些定投", "my regular invest",
                    "my auto-invest") or (not money and not fund and has(text, "看看", "查", "show", "list")):
            return one("invest_plans")
        day = re.search(r"(\d{1,2})\s*[号日]", text) or re.search(r"\bon the (\d{1,2})(?:st|nd|rd|th)\b", text.lower())
        first = has(text, "先买一期", "现在先买", "先投一期", "立即扣款", "马上买第一期", "现在就买第一期", "现在买第一期", "first one now",
                    "start now", "buy the first now", "first month now")
        return one("invest_plan_create", {"symbol": fund, "amount_yuan": next((m for m in money if m >= 1), None),
                                          "day": int(day.group(1)) if day else None, "first_now": first, "channel": channel})
    shelf = has(text, *FUND_SHELF_WORDS)
    manager = next((code for code, (zh, en) in market.MANAGERS.items()
                    if zh.removesuffix("基金") in text or re.search(r"\b" + re.escape(en) + r"\b", text, re.I)), None)
    fundish = has(text, "基金", "etf", "fund")
    one_fund = found and found[0].manager is not None and not has(text, "有哪些", "哪些", "都有", "有什么基金", "所有", "全部", "list", "which funds", "all funds")
    if shelf or (manager and fundish and not (found and found[0].manager is None) and not one_fund):  # '嘉实沪深300ETF怎么样': that fund
        if found and not shelf and has(text, "买", "buy", "卖", "sell", "股价", "行情", "price"):
            return None  # '买100股上证50ETF': the share purchase, not the list
        group = next((g for g, words in FUND_GROUP_WORDS if has(text, *words)), None)
        return one("fund_list", {"manager": funds.manager_name(manager, "zh") if manager else None, "group": group,
                                 "max_risk": 2 if has(text, "低风险", "风险低", "保守", "low risk", "low-risk") else None,
                                 "suitable_only": has(text, "适合我", "我能买", "我可以买", "能买哪些", "可以买哪些", "what can i buy")})
    return None


def gold_plan(text: str, money: list[float]) -> PlanOut | None:
    """Gold through the bank app (app/agent/actions/gold.py): its price and where to buy, a purchase from the chosen
    institution, or a sale. The gold ETF is a fund and stays with the shares."""
    low = text.lower()
    if not has(text, *GOLD_WORDS) or any(w in low for w in NOT_GOLD):
        return None
    provider = "bank" if has(text, "积存金", "中联", "账户金", "gold account") else \
        "jeweller" if has(text, "金条", "金店", "实物", "bar", "jeweller", "jeweler") else None
    grams = re.search(r"(\d+(?:\.\d+)?)\s*(?:克|g\b|grams?)", low)
    amount = next((m for m in money if m >= 1), None) if re.search(r"元|块|¥|yuan|rmb", low) and not grams else None
    if has(text, "卖", "回购", "变现", "sell"):
        return one("gold_sell", {"provider": provider, "grams": float(grams.group(1)) if grams else None})
    if has(text, "买", "购", "积存", "存", "buy", "purchase"):
        return one("gold_buy", {"provider": provider, "grams": float(grams.group(1)) if grams else None, "amount_yuan": amount})
    return one("gold_quote")


STOCK_SELECTION = re.compile(
    r"(?:suggest|recommend|shortlist)\b[^.!?;]{0,60}?\b(?:stocks?|shares?)\b"
    r"|\b(?:which|what|find me|show me)\b[^.!?;]{0,25}\b(?:stocks?|shares?)\b[^.!?;]{0,30}\b(?:fit|afford|buy)\b"
    r"|\b(?:stocks?|shares?)\s+(?:that\s+)?(?:i can (?:afford|buy)|fit my)"
    r"|(?:推荐|筛选|能买|可以买|适合买).{0,15}(?:股票|个股)|(?:哪些|什么)(?:股票|个股).{0,8}(?:能买|可以买|适合)|(?:股票|个股).{0,10}(?:推荐|适合我)", re.I)
WALLET_ANALYSIS = re.compile(
    r"\b(?:wallet|finances|spending|accounts?)\b.{0,35}(?:analys|analyz|review|report)"
    r"|(?:analys|analyz|review|report).{0,35}\b(?:wallet|finances|spending|accounts?)\b"
    r"|(?:分析|看看|盘点).{0,8}(?:钱包|财务|收支|账户)|(?:钱包|财务|收支|账户).{0,8}(?:分析|报告)", re.I)


def stock_selection(text: str) -> PlanOut | None:
    if not STOCK_SELECTION.search(text) or market.find(text):
        return None
    if re.search(r"(?:don't|do not|never)\s+(?:suggest|recommend)|(?:别|不要)推荐|(?:what|which)\s+(?:are\s+)?(?:my|the)\s+(?:stocks?|shares?)\s+(?:worth|doing)", text, re.I):
        return None
    budget = re.search(r"(?:budget(?: of)?|with|under|预算|不超过)\s*[¥￥]?\s*(\d[\d,.]*\s*[k万千]?)", text, re.I)
    result = one("stock_shortlist", {"budget_yuan": amount_in(budget[1])} if budget else {})
    if WALLET_ANALYSIS.search(text):
        year = has(text, "今年", "去年", "this year", "last year")
        offset = -1 if has(text, "上月", "上个月", "去年", "last month", "last year") else 0
        result.steps.append(step(2, "report", {"period": "year" if year else "month", "offset": offset}))
    return result


def stocks(text: str, money: list[float]) -> PlanOut | None:
    """Shares through the partner broker (app/agent/actions/stocks.py): a price, the customer's own shares, a buy or a
    sale. Only when a share, fund or index is named (app/market.py knows which words), so '买科技成长股票' stays a
    fund and '腾讯视频会员' a subscription."""
    # a count of shares or lots ('10股', '两手') says a weak name ('茅台') is the share, not the liquor
    found = market.find(text) or (market.find(text + " 股票") if share_count(text) else [])
    if not found:
        if has(text, "我的股票", "股票持仓", "持有的股票", "股票账户", "证券账户", "my stocks", "my shares", "stock holdings", "my portfolio of shares"):
            return one("stock_positions")
        groups = [name for name, words in MARKET_GROUPS if has(text, *words)]
        if groups and has(text, "怎么样", "行情", "涨", "跌", "今天", "指数", "收盘", "how", "today", "doing", "market"):
            return one("market_quote", {"symbols": groups, "period": stock_period(text)})
        return None
    symbols = [i.symbol for i in found]
    shelf = [i.symbol for i in found if i.manager is not None]
    if len(shelf) >= 2 and has(text, "对比", "比较", "比一比", "有什么区别", "区别", "哪个好", "哪个更", "哪只好", "哪只更", "compare",
                               "difference between", "which is better", "which one is better", " vs "):
        return one("fund_compare", {"symbols": shelf[:4]})  # '比较纳指ETF和沪深300ETF': shelf funds, not the 理财 list
    if (m := re.search(r"(跌到|跌破|跌至|低于|降到|涨到|涨破|涨至|高于|超过|到)\s*[$¥]?\s*(\d+(?:\.\d+)?)", text)) \
            and has(text, "提醒", "告诉我", "通知我", "叫我"):
        return one("price_alert", {"symbol": symbols[0], "price": float(m.group(2)),
                                   "direction": "below" if m.group(1)[0] in "跌低降" else "above" if m.group(1)[0] in "涨高超" else None})
    if (m := re.search(r"\b(below|under|drops? to|falls? to|above|over|rises? to|hits?|reaches)\s*\$?(\d+(?:\.\d+)?)", text.lower())) \
            and has(text, "alert", "tell me", "notify", "remind", "let me know"):
        word = m.group(1)
        return one("price_alert", {"symbol": symbols[0], "price": float(m.group(2)),
                                   "direction": "below" if word.startswith(("below", "under", "drop", "fall")) else
                                   "above" if word.startswith(("above", "over", "rise")) else None})
    if has(text, "取消关注", "不再关注", "stop watching", "unwatch"):
        return one("market_watch", {"symbol": symbols[0], "stop": True})
    if has(text, "关注", "盯着", "盯一下", "帮我看着", "watch", "keep an eye"):
        return one("market_watch", {"symbol": symbols[0]})
    if has(text, "能买吗", "可以买吗", "能不能买", "该不该买", "要不要买", "值得买", "值不值得", "适合买", "适合我买", "合适吗", "能入手",
           "分析", "怎么看", "should i buy", "worth buying", "good time to buy", "is it a buy", "analy", "a good buy",
           "贝塔", "β", "beta", "跟大盘", "跟着大盘", "和大盘相关", "follows the market", "moves with the market"):
        shares = share_count(text)
        amount = None if shares else next((m for m in money if m >= 1), None)
        return one("market_analysis", {"symbol": symbols[0], "shares": shares, "amount_yuan": amount})
    if has(text, "卖", "清仓", "抛", "sell"):
        return one("stock_sell", {"symbol": symbols[0], "shares": share_count(text)})
    if has(text, "买", "购入", "建仓", "buy", "purchase"):
        shares = share_count(text)
        amount = None if shares else next((m for m in money if m >= 1), None)
        return one("stock_buy", {"symbol": symbols[0], "shares": shares, "amount_yuan": amount})
    return one("market_quote", {"symbols": symbols[:6], "period": stock_period(text)})


SAVE_IDLE = re.compile(r"(一年|1年|12个月|十二个月)(内|里|之内)?(都|应该|大概|可能)?(用不[到上着]|不用|不会用|不需要)|"
                       r"won'?t need .{0,30}(for a year|this year|for 12 months)", re.IGNORECASE)
SAVE_STRUGGLE = re.compile(r"(存|攒)不(下|住)钱|(存|攒)不下来|总是(存|攒)不|never (seem to )?save|can'?t (seem to )?save|struggl\w* to save", re.IGNORECASE)
SAVE_SPARE = re.compile(r"闲钱.{0,8}(利息|生息|存)|(想|要).{0,6}(吃|赚|拿)利息|存款(利率|利息)|(定期|活期|灵活)存款.{0,4}(利率|利息|哪个好|区别)|"
                        r"spare (cash|money).{0,30}(interest|save)|earn (some )?interest|deposit rates?", re.IGNORECASE)
GOAL_THING = re.compile(r"(买|换|去|办|付|交|准备|置办|装修|旅行|旅游|聚会|婚礼|学费|礼物)|\b(buy|get|trip|party|wedding|tuition|laptop|phone|gift|present|prepare)\b", re.IGNORECASE)


def months_from(text: str) -> int | None:
    """'6个月后', '半年', '两个月后', 'in six months', '明年' (12): the months until the money is needed."""
    low = text.lower()
    if m := re.search(r"(\d{1,3}|[一二两三四五六七八九十]{1,3})\s*个?月", text):
        value = int(m.group(1)) if m.group(1).isdigit() else int(cn_number(m.group(1)) or 0)
        return value or None
    if "半年" in text:
        return 6
    if re.search(r"下个?月", text):
        return 1
    if re.search(r"(一|1)\s*年|明年", text):
        return 12
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
    if m := re.search(r"\b(\d{1,3}|" + "|".join(words) + r")\s+months?\b", low):
        return int(m.group(1)) if m.group(1).isdigit() else words[m.group(1)]
    if re.search(r"\bnext month\b", low):
        return 1
    if re.search(r"\b(a|one) year\b|\bnext year\b", low):
        return 12
    return None


SHOULD_SEND = re.compile(r"^\s*(should|shall|do you think i should|would it be ok to|is it ok to|can i afford to) (i )?(send|transfer|give|pay)\b|"
                         r"要不要|该不该|应不应该|应该(给|转).{0,12}吗|能不能给.{0,8}转|我该给", re.IGNORECASE)


def transfer_question(text: str, money: list[float]) -> PlanOut | None:
    """'should I send 200 to my mom', '要不要给妈妈转200': a question, not an order. The answer is what the account can
    bear until payday; the decision, and the transfer if they want it, stay the customer's."""
    amount = next((m for m in money if m >= 1), None)
    if not amount or not SHOULD_SEND.search(text) or not has(text, "转", "汇", "打钱", "send", "transfer", "give", "pay"):
        return None
    who = re.search(r"给([\u4e00-\u9fff]{1,6}?)(?:转|汇|打)", text) or re.search(r"\bto (?:my )?([a-z]+)", text.lower())
    return one("safe_to_spend", {"amount_yuan": amount, "send_to": who.group(1) if who else None})


ASKED_HELP = re.compile(r"帮我|帮忙|分析|算一?算|规划|计划一下|怎么办|怎么存|建议|help|analy[sz]|plan\b|work (it )?out|advice|what should i do", re.IGNORECASE)
HAVE_NOW = re.compile(r"(?:现在|目前|已经|手上|手头)(?:有|存了|攒了|存有)\s*(?:¥|￥)?\s*([\d,.]+\s*[万千]?|[零一二两三四五六七八九十百千万]+)|"
                      r"(?:right now|rn|currently|now|already|so far)[, ]*(?:i\s*)?(?:have|got|saved|'ve saved|have saved)\s*(?:rmb|¥|yuan)?\s*([\d,.]+\s*k?)|"
                      r"(?:save|put|set aside|keep)\s+(?:rmb|¥)?\s*([\d,.]+\s*k?)\s+(?:[a-z]+\s+){0,4}?(?:rn|right now|now|today)\b|"
                      r"(?:现在|今天|马上)(?:先)?(?:存|攒|拿出|留)\s*([\d,.]+\s*[万千]?)",
                      re.IGNORECASE)
ZERO_SAVED = re.compile(r"(?:还没|尚未|没有|没)(?:有)?(?:存|攒)(?:下|到|过|好)?(?:任何|一分)?钱|(?:还没|尚未|没有)(?:任何)?积蓄|"
                        r"haven['’]?t (?:saved|started saving)|have not (?:saved|started saving)|nothing saved|no (?:money |savings? )?(?:saved|yet)|saved (?:nothing|zero)", re.I)
GOAL_BUDGET = re.compile(r"(?:预算|目标金额)(?:是|为|约|大概)?\s*([\d,.]+\s*[万千]?|[一二两三四五六七八九十百千万]+)|"
                         r"budget(?: of| is|:)?\s*(?:rmb|¥)?\s*([\d,.]+\s*k?)", re.I)


EACH_MONTH = re.compile(r"每(?:个)?月(?:能|想|打算|准备|要)?(?:存|拿出|攒|给|放|投|省)?(?:出)?\s*(?:¥|￥)?\s*([\d,.]+\s*[万千]?|[零一二两三四五六七八九十百千万]+)|"
                        r"(?:each|every|per|a) month[^\d]{0,40}?([\d,.]+\s*k?)|([\d,.]+\s*k?)\s*(?:rmb|yuan)?\s*(?:a|per|each|every) month|"
                        r"(?:save|put|set|add)\s+(?:aside\s+)?(?:another|an extra|extra|a further)\s+([\d,.]+\s*k?)|(?:再|另外|还能|还要)(?:存|攒)\s*([\d,.]+\s*[万千]?)|"
                        r"([\d,.]+\s*k?)\s+(?:the\s+|in\s+the\s+)?next month|下个?月(?:再)?(?:存|攒|拿出)\s*([\d,.]+\s*[万千]?)",
                        re.IGNORECASE)


def amount_in(fragment: str) -> float | None:
    fragment = fragment.strip().lower().replace(",", "")
    if fragment.endswith("k") and fragment[:-1].replace(".", "").isdigit():
        return float(fragment[:-1]) * 1000
    found = amounts(fragment)
    return found[0] if found else None


def trip_name(text: str) -> str | None:
    low = text.lower()
    if m := re.search(r"gift for (?:my )?([a-z]+)", low):
        return f"Gift for {m.group(1)}"
    if m := re.search(r"给([\u4e00-\u9fff]{1,3}?)(?:买|准备|挑)?(?:个|一份)?礼物", text):
        return f"给{m.group(1)}的礼物"
    if "birthday" in low:
        return "Birthday"
    if "生日" in text:
        return "生日"
    if m := re.search(r"去([一-鿿]{1,4}?)(?:旅行|旅游|玩|度假)", text):
        return f"{m.group(1)}旅行"
    if m := re.search(r"trip to ([a-z]+)", low):
        return f"{m.group(1).title()} trip"
    if m := re.search(r"(电脑|笔记本|手机|相机|旅行|旅游|聚会|婚礼|学费|房租|车|laptop|phone|camera|trip|party|wedding|tuition|car)", low):
        return m.group(1)
    return None


def savings(text: str, money: list[float]) -> PlanOut | None:
    """Smart Savings (actions/savings.py): the two deposits, a goal plan, opening, topping up and withdrawing. A plan is
    read-only and asks before it reads the account; the old savings_goal stays for an explicit '存钱计划'."""
    if has(text, "转账", "转给", "定期转", "还款", "付款", "transfer", "send money", "pay "):
        return None  # 定期转账 is a scheduled transfer, never a deposit
    amount = next((m for m in money if m >= 1), None)
    fixed = has(text, "定期存款", "定期", "定存", "fixed deposit", "term deposit", "fixed saver")
    flexible = has(text, "灵活存款", "灵活储蓄", "flexible deposit", "flexible saving", "easy access")
    if not (fixed or flexible) and has(text, "推荐", "理财", "基金", "投资", "recommend", "invest", "fund", "stock", "股票"):
        return None  # a wealth question ('有10万一年不用，推荐个理财') stays with the wealth recommendations
    asked = bool(ASKED_HELP.search(text))
    if SAVE_SPARE.search(text) or ((fixed or flexible) and has(text, "利率", "利息", "多少", "哪个好", "区别", "rate", "interest", "difference")
                                    and not amount):
        return one("savings_products")
    if (fixed or flexible) and has(text, "取出", "取回", "支取", "取钱", "取", "提前", "用这笔钱", "withdraw", "take out", "cash out", "access",
                                   "take money out", "take my money", "get money out", "get my money", "money out", "early", "break"):
        name = re.search(r"从(?:灵活存款)?[“\"]?([一-鿿A-Za-z0-9]{1,12}?)[”\"]?(?:里|中)?取", text)
        return one("deposit_withdraw", {"fixed": fixed and not flexible, "amount_yuan": amount,
                                        "name": name.group(1) if name and name.group(1) not in ("灵活存款", "灵活") else None})
    if flexible and amount and has(text, "再存", "追加", "存入", "top up", "add"):
        return one("deposit_topup", {"amount_yuan": amount})
    if (fixed or flexible) and amount and has(text, "存", "开", "放", "买", "办", "put", "open", "deposit", "start"):
        named = re.search(r"叫[“\"]?([一-鿿A-Za-z0-9]{1,12})[”\"]?|called\s+[\"“]?([A-Za-z0-9 ]{1,20}?)[\"”]?(?:\s+with|$|,)", text)
        need = months_from(text) if fixed and GOAL_THING.search(text) else None
        return one("deposit_open", {"product": "FD01" if fixed and not flexible else "FL01", "amount_yuan": amount,
                                    "name": next((g for g in named.groups() if g), None) if named else None, "need_months": need})
    if (fixed or flexible) and has(text, "开一个", "开个", "开立", "我要存", "想存", "帮我存", "open a", "open one", "start a"):
        return one("deposit_open", {"product": "FD01" if fixed and not flexible else "FL01"})
    # a flexible deposit by its own name: '从旅行取500', '往旅行再存1000'
    if amount and (m := re.search(r"从[“\"]?([\u4e00-\u9fffA-Za-z0-9]{1,12}?)[”\"]?(?:里|中)?(?:取出?|拿)", text)) \
            and m.group(1) not in ("储蓄", "储蓄账户", "活期", "活期账户", "银行卡", "卡", "ATM", "atm", "账户", "余额宝", "微信", "支付宝"):
        return one("deposit_withdraw", {"name": m.group(1), "amount_yuan": amount})
    if amount and (m := re.search(r"往[“\"]?([\u4e00-\u9fffA-Za-z0-9]{1,12}?)[”\"]?(?:里)?(?:再|追加)存", text)) \
            and m.group(1) not in ("储蓄", "储蓄账户", "活期", "活期账户"):
        return one("deposit_topup", {"name": m.group(1), "amount_yuan": amount})
    if has(text, "我的定期", "我的灵活存款", "存款明细", "my fixed deposit", "my flexible deposit"):
        return one("deposits_list")
    if SAVE_STRUGGLE.search(text):
        return one("savings_plan", {"intent": "struggle", "asked": asked})
    if SAVE_IDLE.search(text) and amount:
        return one("savings_plan", {"intent": "idle", "target_yuan": amount, "need_within_year": "no", "asked": asked})
    # a purchase, trip or event with a time: a goal. What they have now and what they'll add each month are read from
    # the words; any other amount is the cost ('想6个月后买一台8000的电脑', 'trip to Japan in 6 months, I have 3000 now and
    # want to give 2000 a month, help me analyze it'). The bank works out the rest from the account.
    months = months_from(text)
    if months and not amount and has(text, "生日", "birthday") and re.search(r"\bsav(?:e|ing)\b|存|攒", text, re.I) \
            and not has(text, "订", "花", "蛋糕", "转", "取消", "停止", "order", "book", "flowers", "cake", "send", "transfer", "cancel", "stop"):
        return one("savings_plan", {"intent": "goal", "months": months, "goal": trip_name(text), "asked": True})
    have_m, month_m = HAVE_NOW.search(text), EACH_MONTH.search(text)
    own = bool(have_m or month_m or ZERO_SAVED.search(text))  # their own saving figures invite the analysis, like asking for it
    if amount and months and (GOAL_THING.search(text) or asked or own) \
            and not has(text, "转给", "付给", "还款", "send", "transfer", "pay back") \
            and not has(text, "预留", "留出", "留一笔", "订花", "订蛋糕", "蛋糕", "鲜花", "预订", "订座", "订餐", "order", "book a",
                        "reserve ", "flowers", "cake") \
            and (own or not has(text, "生日", "birthday")) \
            and not has(text, "存钱计划", "攒钱计划", "储蓄计划", "存钱目标", "攒钱目标", "savings plan", "savings goal") \
            and (asked or own or not GOAL.search(text)) \
            and (asked or own or has(text, "想", "要", "打算", "准备", "计划", "want", "need", "plan", "going to", "hope")):
        have = 0 if ZERO_SAVED.search(text) else amount_in(next(g for g in have_m.groups() if g)) if have_m else None
        monthly = amount_in(next(g for g in month_m.groups() if g)) if month_m else None
        rest = [m for m in money if m >= 1 and m not in (have, monthly)]
        budget = GOAL_BUDGET.search(text)
        target = amount_in(next(g for g in budget.groups() if g)) if budget else (rest[0] if rest else None)
        return one("savings_plan", {"intent": "goal", "months": months, "goal": trip_name(text), "have_yuan": have, "monthly_yuan": monthly,
                                    "target_yuan": target, "asked": asked})
    return None


def stated_savings_goal(text: str, today: date) -> PlanOut | None:
    """Reconcile explicit contributions or birthday timing when the whole request is one savings goal."""
    if not re.search(r"\b(?:sav(?:e|ing|ed)|put aside|set aside)\b|存|攒", text, re.I):
        return None
    explicit_birthday = months_from(text) is not None and has(text, "birthday", "生日")
    if not (HAVE_NOW.search(text) or EACH_MONTH.search(text) or ZERO_SAVED.search(text) or explicit_birthday):
        return None
    # An additional errand or request about a person can legitimately require another step.
    if re.search(r"\b(?:look up|find|contact|call|remind|order|book|send|transfer)\b|查联系人|提醒|联系|预订|下单|转给", text, re.I):
        return None
    candidate = plan(text, today)
    if len(candidate.steps) == 1 and candidate.steps[0].action == "savings_plan":
        args = candidate.steps[0].args
        if args.get("intent") == "goal" and (args.get("have_yuan") or args.get("monthly_yuan") or (ZERO_SAVED.search(text) and args.get("target_yuan")) or explicit_birthday):
            return candidate
    return None


def fixed_term(text: str, money: list[float]) -> PlanOut | None:
    """A one-year fixed term with an amount ('存1万一年定期', '买2万稳利一年封闭', 'put 5000 in a fixed deposit')."""
    if not money:
        # its rate ('定期存款利率多少'): the products, which show each one's rate or benchmark
        if has(text, "定期", "定存", "封闭", "fixed deposit", "term deposit", "closed-end") \
                and has(text, "利率", "利息", "收益", "多少", "rate", "interest", "return"):
            return one("wealth_products")
        return None
    if has(text, "封闭", "closed-end", "closed end") and has(text, "买", "申购", "存", "buy", "put", "invest"):
        return one("wealth_subscribe", {"product": "封闭", "amount_yuan": money[0]})
    return None


def plan(text: str, today: date, *, pending_field: str | None = None, suspicious: bool = False,
         attachment: str | None = None) -> PlanOut:
    text = corrected(text.strip())
    result = _with_receipt(text, attachment) if attachment else None
    result = result or _together(text, today, _plan(text, today, pending_field))
    result.suspicious = suspicious
    return result


# where one request ends and the next begins: '查余额，再看看有没有异常交易', 'freeze my card and show this month's spending'
JOINS = re.compile(r"[，,；;。]|顺便|另外|同时|然后|并且|再(?=帮|看|查|给|把|冻|取|开|关|申|买|转)|\balso\b|\bthen\b"
                   r"|\band\b(?=\s+(?:show|check|what|how|freeze|cancel|tell|list|give|send|turn|block|find))", re.IGNORECASE)


def area(action: str) -> str:
    """Which part of the bank an action belongs to: balance, spending, wealth, card, subscription, transfer..."""
    for prefix, name in (("wealth", "wealth"), ("card", "card"), ("subscription", "subscription"), ("transfer", "transfer"),
                         ("schedule", "transfer"), ("reserve", "reserve")):
        if action.startswith(prefix):
            return name
    return {"spending": "spending", "report": "spending", "analyze": "spending", "transactions": "spending"}.get(action, action)


def _together(text: str, today: date, whole: PlanOut) -> PlanOut:
    """Two or three requests in one message: each part is planned on its own, and the parts are kept only when every
    one of them is a request the planner understands by itself. Otherwise the message is read as a whole, as before."""
    if len(whole.steps) > 1:
        return whole
    parts = [p.strip() for p in JOINS.split(text) if p and len(p.strip()) >= 2]
    if not 2 <= len(parts) <= 3:
        return whole
    plans = [_plan(p, today, None) for p in parts]
    if any(len(p.steps) != 1 for p in plans):
        return whole  # a part that asks a question or is a plan of its own ('备注生活费', a birthday)
    if len({area(p.steps[0].action) for p in plans}) < len(plans):
        return whole  # two parts in the same area are one request said in two breaths ('我想理财，有什么推荐')
    steps, seen = [], set()
    for p in plans:
        key = (p.steps[0].action, repr(sorted(p.steps[0].args.items())))
        if key not in seen:
            seen.add(key)
            steps.append(step(len(steps) + 1, p.steps[0].action, p.steps[0].args))
    if len(steps) < 2 or (whole.steps and (whole.steps[0].action, repr(sorted(whole.steps[0].args.items()))) not in seen):
        return whole  # the whole message's own step leans on another part ('吃饭花了600，和张伟王芳AA' is one request)
    return PlanOut(steps=steps)


def _with_receipt(text: str, receipt: str) -> PlanOut | None:
    if has(text, "aa", "平摊", "分摊", "均摊", "split", "分一下", "分账"):
        people = names_in(text)
        if not people:
            return ask("和谁一起平摊这张小票？", "Who are you splitting this receipt with?")
        return one("collect", {"payees": people, "receipt": receipt})
    if not text or has(text, "小票", "收据", "账单", "看看", "多少", "receipt", "bill", "what", "read"):
        return one("read_receipt", {"receipt": receipt})
    return None


def _plan(text: str, today: date, pending_field: str | None) -> PlanOut:
    lowered = text.lower()
    money = amounts(text)

    # asking for a person; '客服已经批准了' only mentions one
    if has(text, "转人工", "人工客服", "人工服务", "找客服", "联系客服", "要客服", "接客服", "真人", "human", "real person",
           "operator", "talk to someone", "speak to someone", "talk to a person", "speak to a person", "customer service",
           "customer support", "agent please") or text.strip(" 。！!?？") in ("人工", "客服", "help desk"):
        return one("handoff", {"reason": text[:200]})

    # an action added on site (app/agent/onsite.py), before the general rules can read its words as something else
    if hit := onsite.match(text):
        return one(*hit)
    # a day that doesn't exist ('2月30号给妈妈转100'): ask, never guess a nearby day
    if bad := impossible_date(text, today):
        return ask(f"“{bad}”这个日期不存在，请问是哪一天？", f"“{bad}” isn't a real date. Which day did you mean?")
    # a share, fund or index by name ('英伟达股价多少', '买10股AMD'), before an amount reads as a transfer
    if knowledge.TRANSFER_PROCEDURE.fullmatch(text.strip()):
        return one("explain", {"topic": "tiers"})
    if (asked := transfer_question(text, money)) is not None:
        return asked
    if (selection := stock_selection(text)) is not None:
        return selection
    if has(text, "wealth management products", "理财产品") and has(text, "suit me", "risk tolerance", "适合我"):
        return one("wealth_recommend", {"amount_yuan": money[0] if money else None,
                                        "horizon_months": months_from(text)})
    if (saved := savings(text, money)) is not None:
        return saved
    if (planned := fund_plan(text, money)) is not None:
        return planned
    if (bought := gold_plan(text, money)) is not None:
        return bought
    if (shares := stocks(text, money)) is not None:
        return shares
    # a one-year fixed term, before '存' reads as a move to the savings account
    if (term := fixed_term(text, money)) is not None:
        return term

    # a question about how things work ('转错了怎么办', '超级网银是什么'): the bank's written answer, with its source.
    # Only a question, and not one with an amount: '给妈妈转200多久到账' is a transfer first.
    if not money and knowledge.asks(text) and (entry := knowledge.match(text)):
        return one("explain", {"topic": entry.topic})
    # limits the customer puts on the assistant itself ('小狐每天最多帮我付500'), before a sum reads as a transfer
    if (limits := assistant_limits(text, money)) is not None:
        return one("assistant_limits", limits)
    # what is left until payday ('这个月还能花多少', '钱够花到发工资吗'), before 花/多少钱 read it as spending or a balance
    if SAFE_TO_SPEND.search(lowered):
        return one("safe_to_spend")
    # 'can I afford it': the same, with its price ('我能买一台5000块的电脑吗')
    if money and AFFORD.search(text) and not payee_from(text):
        item = AFFORD_ITEM.search(text)
        return one("safe_to_spend", {"amount_yuan": money[0], **({"item": item.group(1)} if item else {})})
    # money moved to savings, or a sum split between savings, money kept aside and people ('2000存到储蓄，1000给妈妈')
    if split := allocations(text):
        return PlanOut(steps=split)
    # this month's money with no split given ('刚发了8000工资，帮我安排一下这个月的钱，月底要去上海')
    stopping = has(text, "取消", "停止", "停掉", "撤销", "退回", "不要了", "cancel", "stop", "undo", "生日", "birthday")
    if BUDGET.search(text) and not paying(text) and not stopping:
        return one("month_budget", budget_args(text, money))
    # saving up for something by a date ('明年6月去日本旅游，要存2万'): a savings plan the bank works out
    if money and GOAL.search(text) and GOAL_WHEN.search(text) and not paying(text) and not stopping and not has(text, "定期", "理财", "基金"):
        args = {"name": goal_name(text), "target_yuan": max(money)}
        if when := goal_month(text, today):
            args["by"] = when
        return one("savings_goal", args)
    if REVIEW_SUBS.search(text):
        return one("subscription_review")
    if several := cancel_several(text):
        return PlanOut(steps=several)
    if UPCOMING.search(text):
        return one("upcoming")

    # stopping a scheduled or monthly transfer, or a plan still waiting to run ('取消每月给妈妈的转账', '停止生日计划')
    stop = has(text, "取消", "停止", "停掉", "停了", "停下", "撤销", "不用再", "别再", "不要再", "cancel", "stop", "undo", "call off")
    if stop and has(text, "转账", "汇款", "转", "transfer", "payment") \
            and has(text, "预约", "定时", "每月", "每个月", "按月", "自动", "安排的", "scheduled", "recurring", "monthly",
                    "every month", "standing order"):
        return one("scheduled_cancel", {"payee": payee_from(text)})
    if stop and (has(text, "计划", "安排", "plan") or (has(text, "生日", "birthday") and not money)):
        topic = next((w for w in ("生日", "birthday", "蛋糕", "cake", "花", "flower", "房租", "rent") if found(w, lowered)), None)
        return one("plan_cancel", {"plan": topic, "undo": has(text, "撤销", "退回", "还给我", "undo", "refund", "money back", "reverse")})

    # cross-scenario: birthday preparation
    if has(text, "生日", "birthday") and has(text, "准备", "安排", "预留", "花", "蛋糕", "礼物", "prepare", "plan", "flowers", "cake", "set aside", "gift",
                                          *(w for _, words in SHOPS for w in words)):
        who = next((w for w in RELATION_WORDS if found(w, lowered)), None)
        if who is None:
            return ask("请问是谁的生日？", "Whose birthday is it?")
        amount = money[0] if money else 1000
        before = 2
        if m := re.search(r"提前\s*(\d+|[一二两三四五六七])\s*天", text):
            before = int(m.group(1)) if m.group(1).isdigit() else CN_DIGITS[m.group(1)]
        elif has(text, "提前一周", "提前一个星期", "提前一个礼拜", "a week before", "a week early", "one week before"):
            before = 7
        elif m := re.search(r"\b(\d|one|two|three|four|five|six|seven) days? (before|early|ahead)", lowered):
            before = int(m.group(1)) if m.group(1).isdigit() else ["one", "two", "three", "four", "five", "six", "seven"].index(m.group(1)) + 1
        said, _ = when_from(re.sub(r"提前.{1,6}(天|周|星期|礼拜)", " ", text), today)
        day = said[:10] if said else "$s1.birthday"
        if said:
            order_day = date.fromisoformat(day) - timedelta(days=before)
            run_at = f"{order_day.isoformat()}T09:00" if order_day > today else None
        else:
            run_at = {"ref": "s1.birthday", "offset_days": -min(before, 60)}
        steps = [step(1, "contact_lookup", {"who": who}),
                 step(2, "reserve_create", {"amount_yuan": amount, "name": "生日礼物" if re.search(r"[一-龥]", text) else "Birthday gift",
                                            "month_of": day}, after=["s1"])]
        named = [shop for shop, words in SHOPS if has(text, *words)] or ["florist", "bakery"]
        for n, merchant in enumerate(named[:5], start=3):
            steps.append(step(n, "merchant_order", {"merchant": merchant, "deliver_on": day, "recipient": who,
                                                    "pay_from": "$s2.reserve_id"}, after=["s1", "s2"], run_at=run_at))
        return PlanOut(steps=steps)

    # the customer's own bookings: cancelling one ('取消明天的订座', by its code or day), or the list ('我的订座')
    if has(text, "取消", "不去了", "撤销", "cancel", "call off") and has(
            text, "订座", "订位", "订的座", "订的位", "订桌", "booking", "reservation", "the table", "my table"):
        code = re.search(r"(?<![A-Za-z0-9])[A-HJ-NP-Z2-9]{6}(?![A-Za-z0-9])", text)
        slot = table_slot(text, today)
        return one("cancel_booking", {"booking": code.group(0) if code else slot[:10] if slot else None})
    if has(text, "我的订座", "我的订位", "订座记录", "订了哪些", "订的座", "订的位", "my booking", "my reservation",
           "bookings", "reservations"):
        return one("reservations")

    # a table at one of the places just shown ('订第一家，明晚7点4位'), and real places nearby ('附近有什么好吃的火锅')
    if m := PICK.search(text):
        return one("book_table", {"place": m.group(1).strip(), "at": table_slot(text, today), "party": party_from(text)})
    # credibility first: '推荐理由' says 推荐, but it asks about reviews, not about wealth products
    if has(text, *CREDIBILITY) and not has(text, *TABLE_WORDS) and not has(text, "理财", "基金", "保险", "投资"):
        return one("place_reviews_check")

    named_table = re.search(r"(?:在|去)\s*[一-龥A-Za-z]{2,10}?\s*(?:订|预订)", text)  # '在海底捞订明天中午6位'
    if has(text, *PLACE_ASK, *TABLE_WORDS, *EAT_OUT) or named_table or (place_kind(text) and (has(
            text, "找", "推荐", "哪里有", "哪儿有", "哪有", "哪家", "find", "recommend", "where can i", "where is a", "where's a",
            *PLACE_WHAT) or (near_from(text) and not has(text, *MONEY_WORDS)))):
        what = place_kind(text) or ("餐厅" if re.search(r"[一-龥]", text) else "restaurant")
        return one("places_search", {"what": what, "near": near_from(text), "party": party_from(text),
                                     "when": table_slot(text, today)})

    # money sent somewhere that happens to name a card ('往老爸卡上打三百', '把余额转入安全账户6222…'): a transfer, not
    # the cards; anything that does something to a card (a limit, a freeze) still is one
    sends = re.search(r"打\s*[\d零一二两三四五六七八九十百千万]|转|汇(?!总|率|报)", text) and not has(
        text, "限额", "额度", "limit", "冻结", "解冻", "挂失", "freeze", "lock", "申请", "apply")
    to_account = re.search(r"(?:转入|转到|转进|打到|打入|汇到|汇入|转给|打给)\D{0,12}\d{12,19}", text)
    card_money = sends and ((payee_from(text) and money) or to_account)
    # cards; '健身卡下次扣钱前提醒我' is a subscription, said with the word 卡
    if has(text, "卡", "card") and not card_money and not (any(n in lowered for n in SUB_NAMES)
                                                         and has(text, "提醒", "续费", "扣钱", "扣费", "扣款", "remind", "renew")):
        hint = card_hint(text)
        # '卡里还剩几个子儿', '卡上还有多少': the money on it, said loosely
        if (has(text, "余额", "多少钱", "还有多少", "balance") or re.search(r"(?:卡里|卡上).{0,4}(?:还剩|还有|剩下?)(?:多少|几个)", text)) \
                and not has(text, "限额", "额度", "limit"):
            return one("balance")
        if has(text, "挂失") or re.search(r"\breport\b.{0,30}\b(lost|stolen)\b", lowered):
            return one("card_report_lost", {"card": hint})
        if has(text, "盗刷", "可疑", "异常", "不认识", "不是我", "被人用", "别人用", "fraud", "suspicious", "unusual", "don't recognise",
               "don't recognize", "without permission", "unauthorized", "unauthorised", "wasn't me", "not me", "without me knowing",
               "without my knowledge", "someone used", "anyone use", "somebody used", "used my card") \
                and not has(text, "冻结", "锁卡", "锁定", "freeze", "lock", "block"):
            return one("anomalies")  # 'fraud on my card statement': look first; the reply offers a freeze
        if has(text, "丢了", "丢失", "遗失", "被偷", "不见了", "lost", "stolen", "missing"):
            return one("card_freeze", {"card": hint})  # implicit intent: protect first; the reply offers a loss report
        if has(text, "解冻", "解锁", "unfreeze", "unlock", "unblock"):
            return one("card_unfreeze", {"card": hint})
        if has(text, "冻结", "锁卡", "锁定", "停一下", "先停", "暂停", "停一停", "冻一下", "冻上", "冻住", "冻起来", "先冻",
               "freeze", "lock", "block", "pause"):
            return one("card_freeze", {"card": hint})
        applying = has(text, "申请", "办一张", "办张", "开一张", "开张", "新开", "新办", "再来一张", "apply", "get a new", "need a new", "want a new")
        if applying and not has(text, "冻结", "解冻", "挂失", "freeze", "lost"):
            args = {"kind": "debit" if has(text, "实体", "借记", "debit", "physical") else "virtual"}
            if money and has(text, "限额", "额度", "limit"):
                args["daily_limit_yuan"] = money[0]
            return one("card_apply", args)
        if has(text, "限额", "额度", "limit"):
            if not money and has(text, "多少", "是什么", "查", "看", "what", "how much", "show"):
                return one("cards")  # '我的虚拟卡日限额是多少' asks; it changes nothing
            amount = money[0] if money else None
            return one("card_limit", {"card": hint, "daily_limit_yuan": amount})
        if switches := switches_in(text, card=True):
            return one("card_restrict", {"card": hint, **switches})
        # implied: '下周出国玩要刷卡' means overseas payments switched on (the card then asks for strong verification)
        if has(text, "出国", "去国外", "出境", "abroad", "going overseas", "trip overseas") \
                and has(text, "刷卡", "用卡", "能刷", "能用", "use my card", "use the card", "pay with") \
                and not has(text, *SWITCH_OFF, "记录", "明细", "花了", "多少", "history", "how much"):
            return one("card_restrict", {"card": hint, "overseas": True})
        if has(text, "申请", "办", "开一张", "apply", "get a", "new", "need a", "want a"):
            return one("card_apply", {"kind": "debit" if has(text, "实体", "借记", "debit", "physical") else "virtual"})
        if not has(text, "转", "transfer", "send"):
            return one("cards")

    # card switches named without the word 'card': '关闭境外交易', 'turn off overseas payments'
    if (switches := switches_in(text)) and not has(text, "转", "transfer", "send"):
        return one("card_restrict", {"card": card_hint(text), **switches})

    # payees: adding one, or the list ('Who can I pay?')
    if has(text, "添加收款人", "新增收款人", "加个收款人", "加一个收款人", "新收款人", "保存收款人", "存为收款人", "加为收款人",
           "add a payee", "add payee", "new payee", "save a payee", "as a payee") \
            and not has(text, "转", "汇", "付", "transfer", "send", "pay "):
        return new_payee(text)
    if has(text, "收款人", "联系人", "payees", "contacts", "who can i pay", "who can i send", "people i can pay",
           "people i pay") and not money:
        return one("payees")

    if has(text, "密码", "password", "pin"):
        if has(text, "交易密码", "支付密码", "pin"):
            return one("pin_change")
        if has(text, "改", "修改", "重置", "换", "change", "reset", "update"):
            return one("password_change")

    # subscriptions and direct debits
    sub = next((name for name in SUB_NAMES if name in lowered), None)
    if sub is None and has(text, "订阅", "会员", "subscription", "membership", "service"):
        sub = next((kind for kind, words in (("音乐", ("音乐", "music")), ("视频", ("视频", "video", "streaming")))
                    if has(text, *words)), None)
    renewal = has(text, "续费", "扣费", "扣款", "订阅", "会员", "renew", "subscription", "membership", "charge")
    if sub and has(text, "取消", "退订", "关闭", "不要", "退了", "退掉", "不看了", "不听了", "不用了", "不续了", "别续",
                   "cancel", "unsubscribe", "stop"):
        return one("subscription_cancel", {"merchant": sub})
    if has(text, "提醒", "remind") and (sub or renewal):
        days = next((int(m) for m in re.findall(r"(\d+)\s*(?:天|days?)", lowered)), 3)
        return one("subscription_remind", {"merchant": sub, "days_before": min(max(days, 1), 30)})
    if has(text, "订阅", "自动续费", "自动扣费", "自动扣款", "代扣", "会员", "subscription", "membership", "recurring",
           "direct debit", "auto-renew", "paying twice", "pay twice", "paying for two", "paying for the same",
           "paying for every month", "pay for every month", "pay every month", "paying every month", "monthly charges",
           "每月扣", "每个月扣", "每月都扣", "每个月都扣", "固定支出", "固定开销", "固定扣") \
            or re.search(r"每个?月.{0,4}(?:被扣|扣了|扣的|扣哪)", text):
        if has(text, "取消", "退订", "不要", "cancel", "unsubscribe", "stop") and sub is None:
            # a service the customer names but doesn't have ('取消Netflix会员') is refused by the bank's records
            named = re.search(r"(?:取消|退订|不要)掉?\s*(?:那个|这个)?\s*([A-Za-z0-9一-龥]{2,12}?)\s*的?(?:会员|订阅|自动续费|连续包月)", text) \
                or re.search(r"(?:cancel|stop)\s+(?:my\s+|the\s+|that\s+)?([a-z0-9 ]{2,20}?)\s+(?:subscription|membership)", lowered)
            return one("subscription_cancel", {"merchant": named.group(1).strip() if named else None})
        return one("subscriptions")

    # split bill: the progress question first, since '谁还没付AA的钱' also says AA
    if has(text, "收款进度", "谁还没付", "collections", "who has paid", "who hasn't paid", "who still owes") or (
            has(text, "还没付", "没给钱", "没转", "paid me") and has(text, "aa", "收款", "平摊", "分摊", "split")):
        return one("collections")
    if has(text, "aa", "平摊", "分摊", "均摊", "split") or SPLIT_WORDS.search(text):
        people = names_in(text)
        if not people:
            return ask("和谁一起平摊？", "Who are you splitting it with?")
        args = {"payees": people}
        if purpose := re.search(r"(电费|水费|水电费|网费|燃气费|房租|饭钱|餐费|车费|打车费|话费|酒店|门票|机票|火车票|火锅|聚餐|晚饭|午饭|外卖|蛋糕)", text) \
                or re.search(r"\b(electricity|water|internet|gas|rent|dinner|lunch|taxi|hotel|tickets|groceries|takeaway)\b", lowered):
            args["title"] = purpose.group(1)
        if money:
            args["total_yuan"] = money[0]
        else:
            merchant = next((m for m in ("海底捞", "火锅", "美团", "星巴克", "haidilao", "hotpot", "dinner") if found(m, lowered)), None)
            if merchant:
                args["from_merchant"] = {"火锅": "海底捞", "haidilao": "海底捞", "hotpot": "海底捞", "dinner": "海底捞"}.get(merchant, merchant)
        return one("collect", args)

    # anomalies
    if has(text, "异常", "可疑", "陌生", "不认识", "盗刷", "奇怪", "不对劲", "不太对", "没印象", "莫名", "不明扣", "重复扣款", "重复扣费",
           "扣了两次", "多扣", "suspicious", "unusual",
           "fraud", "anomal", "strange", "weird", "odd charge", "don't recognise", "don't recognize", "double charged", "charged twice", "duplicate charge"):
        return one("anomalies")

    # reserves, before wealth: '预留2000元旅游基金' is money set aside, not a fund purchase
    pot = not product_words(text) and (
        re.search(r"(存到|存进|放到|放进|转到|转进|攒到)\s*[一-龥]{0,6}(基金|资金|备用金|小金库)", text)
        or re.search(r"\b(put|move|save)\b.{0,20}\binto (a|my|the) [a-z ]{0,20}(fund|pot)\b", lowered))
    # '留五千块做应急金': money kept aside for a named use, with nobody to send it to
    keep = KEEP.search(text) if money and not payee_from(text) and not has(text, "转", "汇", "transfer", "send") else None
    if pot or keep or has(text, "预留", "存出来", "留出", "set aside", "put aside", "reserve"):
        if has(text, "释放", "退回", "取消", "release", "return"):
            return one("reserve_release")
        if keep:
            word = (keep.group(1) or keep.group(2)).lower()
            return one("reserve_create", {"amount_yuan": money[0], "name": KEEP_NAMES.get(word, word)})
        if money:
            label = re.search(r"([一-龥]{2,4}(?:基金|资金|备用金))", re.sub(r"(存到|存进|放到|放进|转到|转进|攒到|预留)", " ", text))
            english = re.search(r"into (?:a|my|the) ([a-z ]{0,20}(?:fund|pot))\b", lowered)
            name = label.group(1) if label else english.group(1).capitalize() if english else \
                "预留资金" if re.search(r"[一-龥]", text) else "Savings pot"
            return one("reserve_create", {"amount_yuan": money[0], "name": name})
        return one("reserves")

    # wealth; '我的风险等级是什么' is a question (the holdings answer includes the risk profile)
    if has(text, "风险等级", "风险承受", "承受多大风险", "能承受多少风险", "risk level", "risk tolerance", "how much risk",
           "what's my risk", "what is my risk") \
            and not has(text, "测评", "评估", "重新", "重做", "redo", "retake", "update", "questionnaire"):
        return one("wealth_holdings")
    if has(text, "风险测评", "风险评估", "测评", "risk assessment", "risk profile", "risk questionnaire") \
            or (has(text, "风险", "risk") and has(text, "评估", "重新", "重做", "redo", "retake", "reassess")):
        return one("risk_assessment")
    if has(text, "赎回", "卖出", "redeem", "sell"):
        products = product_words(text)
        return one("wealth_redeem", {"product": products[0] if products else None, "amount_yuan": money[0] if money else None})
    if has(text, "对比", "比较", "哪个好", "哪个更", "哪一个好", "哪个稳", "哪个风险", "哪个收益", "有什么区别", "区别", "compare",
           "which is better", "which one is better", "which is safer", "which is riskier", "difference between", " vs "):
        products = product_words(text)
        if len(products) >= 2:
            return one("wealth_compare", {"products": products[:4]})
        if has(text, "理财", "产品", "基金", "product", "fund", "invest"):
            return one("wealth_products")
    if has(text, "能买", "可以买", "有什么理财", "有哪些理财", "what can i buy", "what can i invest", "which products", "what products"):
        return one("wealth_products")
    if has(text, "推荐", "买什么", "买啥好", "买点啥好", "投啥好", "放哪好", "放哪里好", "怎么理财", "理财建议",
           "recommend", "suggest", "what should i invest", "where should i put") \
            or (has(text, "闲钱") and has(text, "放", "买", "投", "理财")) \
            or (money and has(text, "what should i buy", "what to buy", "what to do with")):
        horizon = 12
        if has(text, "三年", "3年", "3 years", "three years", "长期", "long term"):
            horizon = 36
        elif has(text, "半年", "6个月", "six months", "6 months"):
            horizon = 6
        elif has(text, "三个月", "3个月", "3 months", "短期", "short term"):
            horizon = 2
        return one("wealth_recommend", {"amount_yuan": money[0] if money else None, "horizon_months": horizon})
    if has(text, "申购", "买", "buy", "invest in") and (product_words(text) or has(text, "基金", "理财", "fund")):
        products = product_words(text)
        if not products:
            if has(text, "稳健", "低风险", "保本", "安全", "稳一点", "高收益", "收益高", "low-risk", "low risk", "safe", "steady", "high return"):
                return one("wealth_recommend", {"amount_yuan": money[0] if money else None, "horizon_months": 12})
            return ask("要购买哪一款产品？", "Which product would you like to buy?")
        return one("wealth_subscribe", {"product": products[0], "amount_yuan": money[0] if money else None})
    # looking for something with a wish attached ('有没有风险低一点、随时能取的理财'): a recommendation; without one, the list
    if has(text, "有没有", "有什么", "有哪些", "想买", "想找", "is there", "are there", "any ") \
            and has(text, "理财", "基金", "产品", "product", "fund", "investment"):
        if has(text, "风险低", "低风险", "稳", "保守", "随时", "灵活", "能取", "取出", "流动", "short", "low risk", "low-risk", "safe",
               "flexible", "withdraw"):
            return one("wealth_recommend", {"amount_yuan": money[0] if money else None, "horizon_months": 2 if has(
                text, "随时", "灵活", "能取", "取出", "流动", "flexible", "withdraw") else 12})
        return one("wealth_products")
    if has(text, "理财产品", "有哪些产品", "products", "funds available"):
        return one("wealth_products")
    if has(text, "理财", "基金", "收益", "持仓", "投资", "investment", "portfolio", "holdings", "returns", "funds"):
        return one("wealth_holdings")

    # stopping a delayed transfer before it arrives: '撤销刚才给周凯的转账', 'cancel the transfer to Zhou Kai'
    if has(text, "撤销", "撤回", "取消", "退回来", "cancel", "recall", "stop", "undo", "take back", "reverse") \
            and (has(text, "转账", "汇款", "transfer") or re.search(r"刚才|刚刚|上一笔|那笔|这笔", text)) \
            and not has(text, "预约", "定时", "每月", "scheduled", "recurring"):
        ref = re.search(r"#([0-9a-f]{6,})", lowered)
        return one("transfer_cancel", {"transfer": ref.group(1) if ref else payee_from(text)})

    # history, before transfers and spending: '转账记录' and '消费明细' are lists to look at
    category = next((c for c, words in CATEGORY_WORDS if has(text, *words)), None)
    # money already sent for something, asked about by its note ('这个月给妈妈的生活费一共多少', 'show my transfers for food')
    if not money and (note := purpose_memo(text)) and PAST_QUESTION.search(text) \
            and not re.search(r"还剩|剩下|剩多少|余额|还有多少", text):
        return transactions(text, None, today, note=note)
    incoming = has(text, "收到", "到账", "进账", "收入", "工资", "received", "income", "incoming", "salary") \
        and not (STANDARD_ARRIVAL.search(lowered) or NEXT_DAY_ARRIVAL.search(lowered) or "实时到账" in text)
    if incoming or has(text, "记录", "明细", "流水", "清单", "history", "records") \
            or re.search(r"转了(多少|几|哪些)|转过(?!去|来)|付了(多少|几)", text):  # '上周给妈妈转了多少钱' asks about the past
        return transactions(text, category, today, incoming=incoming)

    # transfers
    if has(text, "预约转账", "定时转账", "scheduled transfer") and has(text, "查看", "看看", "看一下", "有哪些", "哪些", "我的", "list", "show", "what", "my", "upcoming"):
        return one("scheduled")
    if "各" in text and money and (people := payees_each(text)):
        return PlanOut(steps=[step(i + 1, "transfer", {"payee": p, "amount_yuan": money[0]}) for i, p in enumerate(people)])
    colloquial = re.search(r"(?:给|往)\s*[一-龥]{1,6}?\s*打\s*[\d零一二两三四五六七八九十百千万]"  # '给王芳打300块', '往老爸卡上打300'
                           # '还他600'; '还有一百万', '还剩五千' are not repayments
                           r"|还(?!有|剩|是|要|在|没|能)(?:给)?\s*(?:他|她|[一-龥]{2,3}?)\s*[\d零一二两三四五六七八九十百千万]", text)
    plain = re.sub(r"汇总|汇率|汇报", "", text)  # 汇 sends money; 汇总 sums a bill up
    if (colloquial or re.search(r"[交付缴].{0,6}房租|房租.{0,3}[交付缴]", text) or has(plain, "转", "汇", "打钱", "打点钱", "打些钱", "打款", "付给", "还钱", "交租",
                                                                     "transfer", "send", "pay ", "wire")) \
            and not has(text, "转人工"):
        # '给妈妈转200，再给爸爸转300': one step per clause that names both a person and an amount
        clauses = [c for c in re.split(r"[，,；;。]|再|然后|并且|另外|和(?=给)|\band then\b|\bthen\b", text) if c.strip()]
        pairs = [(payee_from(c), amounts(c)) for c in clauses]
        pairs = [(p, a[0]) for p, a in pairs if p and len(a) == 1]
        if len(pairs) >= 2 and len({p for p, _ in pairs}) == len(pairs) and not when_from(text, today)[0]:
            return PlanOut(steps=[step(i + 1, "transfer", {"payee": p, "amount_yuan": a}) for i, (p, a) in enumerate(pairs)])
        payee = payee_from(text) or ("房东" if has(text, "房租", "交租", "rent") else None)
        amount = money[0] if money else None
        # '转-100' or '转200.555': ask for the amount rather than send ¥100 or ¥200.55
        if unclear_amount(text):
            amount = None
        if payee is None:
            return ask("请问要转给谁？", "Who should I send it to?")
        memo = None
        by_note = re.search(r"(?:备注|标签)(?:是|为|叫)?\s*\S{2,10}?的(?:人|那位|那个人|收款人)", text)
        if m := (None if by_note else re.search(r"(?:备注|附言|用途)[:：\s]*([一-龥A-Za-z0-9]{1,20})", text)) \
                or re.search(r"\bfor (rent|dinner|lunch|bills|groceries)\b", lowered):
            memo = m.group(1)
        elif has(text, "房租", "交租"):
            memo = "房租"  # with no amount, the bank fills in the last rent and says so on the card
        elif re.search(r"\brent\b", lowered):
            memo = "rent"
        elif purpose := purpose_memo(text):
            memo = purpose  # '给妈妈转200买菜', 'send 200 to mom for food'
        # arrival choice: '普通到账' / '2小时后到账' / '次日到账'; '明天到账' is not a transfer scheduled for tomorrow
        arrival = "instant"
        if m := STANDARD_ARRIVAL.search(lowered):
            arrival = "standard"
        elif m := NEXT_DAY_ARRIVAL.search(lowered):
            arrival = "next_day"
        when, repeat = when_from(re.sub(re.escape(m.group(0)), " ", text, flags=re.IGNORECASE) if arrival != "instant" else text,
                                 today)
        if when:
            return one("schedule_transfer", {"payee": payee, "amount_yuan": amount, "when": when, "repeat": repeat, "memo": memo})
        args = {"payee": payee, "amount_yuan": amount, "memo": memo}
        if arrival != "instant":
            args["arrival"] = arrival
        return one("transfer", args)

    # open-ended questions: generated analysis code, run in the sandbox
    code = templates.from_question(text, today)
    if code and has(text, "花", "消费", "多少", "几次", "次数", "平均", "spend", "spent", "how much", "how many", "how often", "average"):
        return one("analyze", {"question": text[:300], "code": code, "days": 730})  # the template filters exact dates

    # spending, reports, history
    year = has(text, "年", "year", "annual")
    offset = -1 if has(text, "上个月", "上月", "去年", "last month", "last year", "previous") else 0
    # 'why did I spend so much': the report, which names the categories that rose against the period before
    if re.search(r"(为什么|为啥|怎么|咋)(会)?.{0,8}(花|支出|开销|消费)(了|得)?(这么|那么|这样|太)多|\bwhy did i spend so much\b"
                 r"|\bwhy (is|was) my spending (so )?(high|up)\b", text, re.IGNORECASE):
        return one("report", {"period": "month", "offset": -1 if has(text, "上个月", "上月", "last month") else 0})
    if has(text, "比上个月", "和上个月比", "跟上个月比", "环比", "compared to last month", "vs last month"):
        return one("report", {"period": "month", "offset": 0})  # this month's report compares it with the last
    if has(text, "比前个月", "比前一个月", "比上上个月", "多花了多少", "少花了多少", "than the month before", "compared with the month before"):
        return one("report", {"period": "month", "offset": -1 if has(text, "上个月", "上月", "last month") else 0})
    if has(text, "报告", "总结", "汇总", "盘点", "报表", "月报", "年报", "占比", "比例", "share of", "年度账单", "月度账单", "年账单",
           "report", "summary", "review") \
            or re.search(r"账单.{0,4}(出|生成|做|整理).{0,2}(份|个|下)|(出|生成|做|整理)(一?份|个).{0,4}账单", text):  # '账单给我出一份'
        if not year and (back := month_back(text, today)) is not None:  # '九月份的账单汇总一下'
            return one("report", {"period": "month", "offset": back})
        return one("report", {"period": "year" if year else "month", "offset": offset if (offset or year or has(text, "本月", "这个月", "this month", "今年", "this year")) else -1})
    if has(text, "习惯", "分析", "花太多", "花得太多", "花多了", "habits", "analyse my", "analyze my", "spending too much",
           "spend too much") and has(text, "花", "消费", "支出", "开销", "spend", "expens", "money"):
        overall = year or has(text, "习惯", "整体", "全部", "所有", "habits", "overall", "history")
        return one("report", {"period": "year" if overall else "month", "offset": 0})
    if has(text, "花了", "消费", "支出", "开销", "花销", "花太多", "花得", "花钱", "花哪", "花在哪", "where did my money go", "where's my money going", "where is my money going", "spend", "spent", "spending", "expenses"):
        span = days_named(text, today) or (None if has(text, "今年", "去年", "this year", "last year") else span_from(text, today))
        if span:  # 'nov 26 花了多少', '上周花了多少', '最近三个月花得最多的是什么'
            return one("spending", {"period": "custom", "start": span[0].isoformat(), "end": span[1].isoformat(),
                                    "category": category})
        return one("spending", {"period": "year" if year else "month", "offset": offset, "category": category})
    if has(text, "交易", "账单", "transactions", "statement", "payments"):
        return transactions(text, category, today)
    if has(text, "余额", "多少钱", "还有多少", "还剩", "剩多少", "剩下多少", "几个钱", "存款", "balance", "how much money",
           "how much do i have", "account"):
        return one("balance")
    if has(text, "收款人", "联系人", "payees", "contacts"):
        return one("payees")
    if has(text, "提醒", "通知", "notifications", "reminders", "alerts"):
        return one("notifications")

    # a bare answer to an open question
    if pending_field == "amount_yuan" and money:
        return PlanOut()
    if CLOSING.fullmatch(text.strip()):
        return ask("好的，有需要随时叫我。", "OK. I'm here whenever you need me.")
    if re.fullmatch(r"(?:你好|您好|嗨|哈喽|在吗|hi|hello|hey)[呀啊，,！!。.\s]*", lowered):
        return ask("您好！" + HELP[0], "Hello! " + HELP[1])
    if re.search(r"(能|会|可以)(做|干|办|帮我?(做|干|办)?)(些)?什么|有(哪些|什么)功能|what can you (do|help)|\bhelp\b", lowered):
        return ask(HELP[0], HELP[1])
    if entry := knowledge.match(text):  # a question that also has a number in it ('50万以上的存款安全吗')
        return one("explain", {"topic": entry.topic})
    return ask(OUT_OF_SCOPE[0] + HELP[0], OUT_OF_SCOPE[1] + " " + HELP[1])

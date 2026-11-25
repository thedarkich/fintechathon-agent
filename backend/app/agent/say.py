"""What the model may say in its own words: a short answer to the question in a message ("给妈妈转200，够她买个新手机
吗"), next to the plan for its request. Without it, a message that both asks and requests got only the confirm card.

The model writes these words; code decides whether they are shown, and they never decide anything. Each check below
answers a risk of letting a model talk:

- too long: at most three sentences, cut at a sentence's end;
- claiming the bank did something ('已转', 'I've sent it'): only the bank's own card and receipt say what was done;
- the customer's own money ('您的余额', 'your balance'): those figures come from the bank's code, never from the model;
- a figure stated as fact: a number the customer didn't give must come with a word that marks it rough (约, 大概, about,
  typically); a sentence with a bare figure is dropped;
- asking for a PIN, a code or a password, or sending a link (screening.unsafe_reply);
- promising returns or picking investments ('稳赚', 'guaranteed', '建议买入');
- scam wording (screening's scam flags), and anything at all when the message itself was flagged: the bank's warning
  speaks then, not the model.

A failed check drops the sentence or the whole answer and is written to the audit log; the plan itself still stands.
"""

import re

from app.agent import screening

MAX_SENTENCES = 3
MAX_CHARS = {"zh": 150, "en": 320}

EN_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“(])")

DONE = re.compile(
    r"已(?:经)?(?:为您|帮你|帮您)?(?:转|汇|付|支付|转账|办|办好|完成|取消|冻结|解冻|预约|预订|下单|订|开通|关闭|存|提交|发送)"
    r"|(?:转|汇|付|办|弄)好了|搞定了|\bI(?:'ve| have)\s+(?:sent|paid|transferred|done|cancell?ed|frozen|booked|ordered|"
    r"set up|scheduled|moved|completed)|\b(?:has|have) been (?:sent|paid|transferred|done|cancell?ed|frozen|booked|completed)"
    r"|\b(?:is|it's) (?:done|sent|on its way)\b|\bdone for you\b", re.I)
OWN_MONEY = re.compile(
    r"(?:您|你)的?(?:账户|余额|存款|结余|工资|收入|活期|储蓄|理财|持仓|额度)|余额|账户里|卡里|还剩|结余"
    r"|\byour (?:balance|account|savings|salary|income|holdings|limit)s?\b|\byou (?:have|still have|'ve got) ¥|\bin your account\b",
    re.I)
INVEST = re.compile(r"稳赚|保本|保证收益|一定涨|肯定涨|必涨|建议(?:你|您)?(?:买入|买|抄底|加仓|卖出)|推荐(?:你|您)?买"
                    r"|guaranteed|risk[- ]free|can't lose|sure to (?:rise|go up)|you should (?:buy|sell)\b", re.I)
ROUGH = re.compile(r"约|大约|大概|左右|上下|一般|通常|往往|起|多数|大多|不等|以上|以内|至少|几(?:百|千|十|万)|上千|上万|成百"
                   r"|\b(?:about|around|roughly|approximately|typically|usually|generally|from|at least|or so|or more|"
                   r"upwards of|up to|under|over|range|between|starting)\b|~|≈", re.I)
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def sentences(text: str, lang: str) -> list[str]:
    text = " ".join(text.split())
    if lang == "en" or not re.search(r"[一-鿿]", text):
        return [s.strip() for s in EN_SENTENCE.split(text) if s.strip()]
    return [s.strip() for s in re.findall(r"[^。！？!?]+[。！？!?]*", text) if s.strip()]


def check(text: str | None, lang: str, said_by_customer: str, *, flagged: bool) -> tuple[str | None, list[str]]:
    """(what may be shown, why anything was dropped). None when nothing is left to show."""
    if not text or not text.strip():
        return None, []
    if flagged:
        return None, ["MESSAGE_FLAGGED"]
    whole = text.strip()
    if screening.unsafe_reply(whole):
        return None, ["ASKS_FOR_SECRET_OR_LINK"]
    if DONE.search(whole):
        return None, ["CLAIMS_DONE"]
    if INVEST.search(whole):
        return None, ["INVESTMENT_ADVICE"]
    if set(screening.screen(whole)) & set(screening.SCAM_FLAGS):
        return None, ["SCAM_WORDING"]
    given = set(NUMBER.findall(said_by_customer))
    kept, why = [], []
    for sentence in sentences(whole, lang):
        if OWN_MONEY.search(sentence):
            why.append("OWN_MONEY")
            continue
        new = [n for n in NUMBER.findall(sentence) if n not in given]
        if new and not ROUGH.search(sentence):
            why.append("FIGURE_AS_FACT")
            continue
        kept.append(sentence)
    if len(kept) > MAX_SENTENCES:
        why.append("TOO_LONG")
        kept = kept[:MAX_SENTENCES]
    out = (" " if lang == "en" else "").join(kept).strip()
    limit = MAX_CHARS["en" if lang == "en" else "zh"]
    while len(out) > limit and len(kept) > 1:  # three long sentences: the first ones only
        kept = kept[:-1]
        out = (" " if lang == "en" else "").join(kept).strip()
        why.append("TOO_LONG")
    if len(out) > limit:
        return None, [*why, "TOO_LONG"]
    return out or None, why

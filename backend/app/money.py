"""Integer fen in, formatted yuan out. Floats never touch a balance."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_FEN = 10_000_000_00  # ¥10,000,000: far above anything the demo bank allows


class AmountError(ValueError):
    """Not an amount the bank can hold: not a number, infinite, or over MAX_FEN. Callers that plan a step turn it
    into the customer's 'that amount isn't valid' refusal; anything left uncaught would end the request."""


def to_fen(yuan) -> int:
    try:
        value = Decimal(str(yuan))
    except (InvalidOperation, ValueError):
        raise AmountError("not an amount") from None
    if not value.is_finite():
        raise AmountError("not an amount")
    if abs(value) * 100 > MAX_FEN + 1:  # before rounding: a huge number would overflow the rounding itself
        raise AmountError("amount out of range")
    fen = int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if abs(fen) > MAX_FEN:
        raise AmountError("amount out of range")
    return fen


def yuan(fen: int) -> str:
    """'¥1,234.50' (negative amounts as '-¥1,234.50')."""
    sign = "-" if fen < 0 else ""
    whole, cents = divmod(abs(fen), 100)
    return f"{sign}¥{whole:,}.{cents:02d}"


def plain(fen: int) -> str:
    """'1234.50', for places where the currency is already stated."""
    sign = "-" if fen < 0 else ""
    whole, cents = divmod(abs(fen), 100)
    return f"{sign}{whole}.{cents:02d}"


def bp(points: int) -> str:
    return f"{points / 100:.2f}%"


DIGITS = "零壹贰叁肆伍陆柒捌玖"


def _four(group: int) -> str:
    """1005 → '壹仟零伍', 1050 → '壹仟零伍拾', 10 → '壹拾'."""
    out, gap = "", False
    for unit, digit in zip(("仟", "佰", "拾", ""), f"{group:04d}", strict=True):
        if digit == "0":
            gap = bool(out)
            continue
        out += ("零" if gap else "") + DIGITS[int(digit)] + unit
        gap = False
    return out


def capitals(fen: int) -> str:
    """The amount as a Chinese bank slip writes it (大写): ¥200 → '贰佰元整', ¥10,200.30 → '壹万零贰佰元叁角整',
    ¥100.05 → '壹佰元零伍分', ¥0.01 → '壹分'. Banks print it next to the figures so a slip can't be misread or altered."""
    if fen < 0:
        return "负" + capitals(-fen)
    whole, cents = divmod(fen, 100)
    jiao, fen_digit = divmod(cents, 10)
    out = ""
    if whole:
        groups = []
        while whole:
            whole, group = divmod(whole, 10_000)
            groups.append(group)
        gap = False
        for i in range(len(groups) - 1, -1, -1):
            if groups[i] == 0:
                gap = bool(out)
                continue
            out += ("零" if out and (gap or groups[i] < 1000) else "") + _four(groups[i]) + ("", "万", "亿")[i]
            gap = False
        out += "元"
    if jiao:
        out += DIGITS[jiao] + "角"
    elif fen_digit and out:
        out += "零"
    if fen_digit:
        return out + DIGITS[fen_digit] + "分"
    return out + "整" if out else "零元整"

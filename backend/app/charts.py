"""Charts for the chats: an answer's figures as a picture, read at a glance.

Every figure, every label and every bar's length is worked out here, by code, from the same result the reply's text
comes from; the model never writes a number on a chart. A chart is plain data (the Mini Program draws it with blocks,
no chart library): a headline figure (`big`) and up to three parts of four shapes:

- columns: money over time (a bar per day or month), the highest one marked;
- bars: one row per category, merchant or product, its share and its change against the period before;
- split: the parts of a whole (where the salary goes, what the accounts hold), widths adding up to 100;
- progress: how far towards a target (a savings goal, a split bill being paid back);
- line: a price over time (a share's daily closes), scaled between the period's low and high;
- facts: short lines with a mark (▲ ▼ ✓ ✗), for both sides of a question and the steps an answer took.

`aria` says the same in one sentence, for a screen reader and for 长辈模式's read-aloud.
"""

from __future__ import annotations

from app.bank.categories import label as category_label
from app.money import yuan

# the web app's category colours (frontend/src/index.css --cat-*), so a category looks the same everywhere
CATEGORY_COLOR = {
    "housing": "#2a78d6", "dining": "#eb6834", "groceries": "#1baf7a", "shopping": "#eda100", "health": "#e87ba4",
    "travel": "#008300", "utilities": "#6250d6", "transport": "#e34948", "family": "#884466", "transfer": "#003377",
    "digital": "#cc0099", "entertainment": "#555511", "gifts": "#661100",
}
GREY = "#a3a9b2"
GREEN = "#1a7f4f"
RED = "#c62828"
AMBER = "#e3a008"
# for parts that aren't categories (accounts, products, a salary's split), in this order
SERIES = ("#1a7f4f", "#2a78d6", "#eda100", "#6250d6", "#e87ba4", "#1baf7a", "#eb6834")
MAX_ROWS = 6

# answers whose chart says everything the text said (its headline figure, the rows it listed): the chat shows the
# chart in place of the text
SHORT = {"savings_plan", "stock_shortlist", "funds", "invest_plans", "savings_products", "deposits", "report", "spending", "analysis", "balances", "safe_to_spend", "market", "market_analysis"}
# the answers 'show it as a chart' can draw again: reads only, never a step that needs a yes
REDRAW = {"report", "spending", "transactions", "analyze", "balance", "safe_to_spend", "upcoming", "collections",
          "wealth_holdings", "wealth_products", "wealth_compare", "wealth_recommend", "market_quote", "stock_positions"}


def t(lang: str, zh: str, en: str) -> str:
    return zh if lang == "zh" else en


def money(fen: int) -> str:
    """¥1,234 when whole yuan, else ¥1,234.56: a chart's labels stay short."""
    text = yuan(fen)
    return text[:-3] if text.endswith(".00") else text


def width(value: float, top: float) -> int:
    """A bar's length in percent of the longest; anything above zero stays visible."""
    if value <= 0 or top <= 0:
        return 0
    return max(2, min(100, round(value / top * 100)))


def widths(values: list[int]) -> list[int]:
    """Split widths that add up to exactly 100 (largest remainder), each part above zero at least 1."""
    total = sum(v for v in values if v > 0)
    if total <= 0:
        return [0 for _ in values]
    raw = [max(v, 0) / total * 100 for v in values]
    out = [int(r) for r in raw]
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)[: 100 - sum(out)]:
        out[i] += 1
    for i, v in enumerate(values):  # a tiny part is still drawn: take the point from the largest
        if v > 0 and out[i] == 0:
            out[i] = 1
            out[out.index(max(out))] -= 1
    return out


def change(now: int, before: int, lang: str, *, spending: bool) -> tuple[str | None, str | None]:
    """'▲63%' and its tone: 'bad' (red) or 'good' (green). Spending more is bad; money held growing is good."""
    if before <= 0:
        return None, None
    pct = (now - before) / before * 100
    if abs(pct) < 0.5:
        return t(lang, "持平", "flat"), None
    arrow = "▲" if pct > 0 else "▼"
    tone = ("bad" if pct > 0 else "good") if spending else ("good" if pct > 0 else "bad")
    return f"{arrow}{abs(pct):.0f}%", tone


def signed(fen: int) -> str:
    return ("+" if fen > 0 else "−") + money(abs(fen))


def chart(title: str | None, parts: list[dict], *, big: dict | None = None, note: str | None = None,
          aria: str = "") -> dict:
    return {"title": title, "big": big, "parts": [p for p in parts if p], "note": note, "aria": aria or (title or "")}


def bars(title: str | None, rows: list[dict], *, note: str | None = None) -> dict | None:
    """rows: label, value (for the length), show, and optionally hint, color, delta, tone."""
    rows = [r for r in rows if r.get("value") is not None]
    if not rows:
        return None
    top = max(abs(r["value"]) for r in rows)
    return {"type": "bars", "title": title, "note": note,
            "rows": [{"label": r["label"], "show": r["show"], "w": width(abs(r["value"]), top), "hint": r.get("hint"),
                      "color": r.get("color") or GREEN, "delta": r.get("delta"), "tone": r.get("tone")} for r in rows]}


def split(title: str | None, parts: list[dict], *, note: str | None = None) -> dict | None:
    """parts: label, value (fen, above zero), show, color; widths add up to 100."""
    parts = [p for p in parts if p["value"] > 0]
    if len(parts) < 2:
        return None
    total = sum(p["value"] for p in parts)
    return {"type": "split", "title": title, "note": note,
            "parts": [{"label": p["label"], "show": p["show"], "w": w, "hint": f"{p['value'] / total * 100:.0f}%",
                       "color": p["color"]} for p, w in zip(parts, widths([p["value"] for p in parts]), strict=True)]}


def columns(title: str | None, points: list[tuple[str, int]], lang: str, *, short=lambda s: s, note: str | None = None) -> dict | None:
    """points: (label, value). The highest is marked and named; the axis shows the first and last labels."""
    if len(points) < 2 or not any(v > 0 for _, v in points):
        return None
    top = max(v for _, v in points)
    peak = next(i for i, (_, v) in enumerate(points) if v == top)
    return {"type": "columns", "title": title, "note": note,
            "points": [{"h": width(v, top), "on": i == peak} for i, (_, v) in enumerate(points)],
            "from": short(points[0][0]), "to": short(points[-1][0]),
            "peak": t(lang, f"最高 {short(points[peak][0])} {money(top)}", f"Peak {short(points[peak][0])} {money(top)}")}


def line(title: str | None, points: list[list], lang: str, *, show=str, note: str | None = None) -> dict | None:
    """points: [day, close] oldest first. Each point's height is its place between the period's low (0) and high (100),
    so a share that moved 3% still fills the box; at most 60 points (a phone is narrow), the last one always kept."""
    closes = [(p[0], p[1]) for p in points if p[1] is not None]
    if len(closes) < 2:
        return None
    step = max(1, -(-len(closes) // 60))
    sample = closes[::step]
    if sample[-1] != closes[-1]:
        sample.append(closes[-1])
    values = [c for _, c in closes]
    low, high = min(values), max(values)
    span = (high - low) or 1
    long = closes[0][0][:4] != closes[-1][0][:4] and len(closes) > 130
    return {"type": "line", "title": title, "note": note, "up": values[-1] >= values[0],
            "points": [{"y": round((c - low) / span * 100, 1)} for _, c in sample],
            # over half a year the axis needs the year: '2025-11' to '2026-11', not '11-24' to '11-25'
            "from": closes[0][0][:7] if long else day_label(closes[0][0]), "to": closes[-1][0][:7] if long else day_label(closes[-1][0]),
            "low": t(lang, f"最低 {show(low)}", f"Low {show(low)}"), "high": t(lang, f"最高 {show(high)}", f"High {show(high)}")}


def progress(title: str | None, done: int, target: int, lang: str, *, note: str | None = None) -> dict | None:
    if target <= 0:
        return None
    pct = min(100, round(done / target * 100))
    return {"type": "progress", "title": title, "note": note, "w": pct if done <= 0 else max(2, pct),
            "left": f"{money(done)} / {money(target)}", "right": f"{pct}%"}


def top_rows(rows: list[dict], lang: str) -> list[dict]:
    """The largest MAX_ROWS - 1, and the rest added up as 其他."""
    if len(rows) <= MAX_ROWS:
        return rows
    kept, rest = rows[: MAX_ROWS - 1], rows[MAX_ROWS - 1:]
    total = sum(r["value"] for r in rest)
    return [*kept, {"label": t(lang, f"其他 {len(rest)} 项", f"{len(rest)} others"), "value": total, "show": money(total),
                    "color": GREY}]


def category_rows(categories: list[dict], lang: str, changes: list[dict] | None = None) -> list[dict]:
    before = {c["category"]: c["previous_fen"] for c in changes or []}
    rows = []
    for c in categories:
        row = {"label": category_label(c["category"], lang), "value": c["fen"], "show": money(c["fen"]),
               "hint": f"{c['share'] * 100:.0f}%", "color": CATEGORY_COLOR.get(c["category"], GREY)}
        if changes is not None:
            moved = c["fen"] - before.get(c["category"], 0)
            if abs(moved) >= 100:
                row["delta"], row["tone"] = signed(moved), ("bad" if moved > 0 else "good")
        rows.append(row)
    return top_rows(rows, lang)


def day_label(text: str) -> str:
    """'2026-11-03' → '11-03', '2026-11' → '2026-11'."""
    return text[5:10] if len(text) >= 10 else text


# --- one builder per answer ---


def report(card: dict, lang: str) -> dict:
    month = card["period"] == "month"
    name = card["start"][:7] if month else card["start"][:4]
    to_date = "" if card["complete"] else t(lang, "（截至今天）", " (to date)")
    moved, tone = change(card["spend_fen"], card["previous_spend_fen"], lang, spending=True)
    against = t(lang, "比上期同期" if not card["complete"] else "比上期", "vs the same days before" if not card["complete"] else "vs before")
    big = {"label": t(lang, f"{name} 支出{to_date}", f"Spent in {name}{to_date}"), "value": money(card["spend_fen"]),
           "change": f"{moved} {against}" if moved else None, "tone": tone,
           "sub": t(lang, f"收入 {money(card['income_fen'])} · 结余 {signed(card['net_fen'])}",
                    f"Income {money(card['income_fen'])} · net {signed(card['net_fen'])}")}
    over_time = columns(t(lang, "每天支出" if month else "每月支出", "Spending by day" if month else "Spending by month"),
                        [(p["label"], p["fen"]) for p in card["series"]], lang, short=day_label)
    by_category = bars(t(lang, "按类别（与上期相比）", "By category (change vs before)"),
                       category_rows(card["categories"], lang, card.get("changes")))
    top = card["categories"][:2]
    aria = t(lang, f"{name}支出{money(card['spend_fen'])}" + (f"，{moved}" if moved else "")
             + "".join(f"；{category_label(c['category'], 'zh')}{money(c['fen'])}" for c in top),
             f"Spent {money(card['spend_fen'])} in {name}" + (f", {moved}" if moved else "")
             + "".join(f"; {category_label(c['category'], 'en')} {money(c['fen'])}" for c in top))
    return chart(None, [over_time, by_category], big=big, aria=aria)


def spending(card: dict, lang: str) -> dict:
    span = f"{card['start'][5:]} ~ {card['end'][5:]}"
    big = {"label": t(lang, f"{span} 支出", f"Spent {span}"), "value": money(card["spend_fen"]),
           "sub": t(lang, f"收入 {money(card['income_fen'])} · {card['count']} 笔支出",
                    f"Income {money(card['income_fen'])} · {card['count']} payments")}
    by_category = bars(t(lang, "按类别", "By category"), category_rows(card["categories"], lang)) \
        if len(card["categories"]) > 1 else None
    return chart(None, [by_category], big=big,
                 aria=t(lang, f"{span}支出{money(card['spend_fen'])}", f"Spent {money(card['spend_fen'])} {span}"))


def analysis(card: dict, lang: str) -> dict | None:
    from app.agent.actions.analysis import fmt

    unit = card.get("unit") or "yuan"
    rows = [r for r in card.get("rows") or [] if isinstance(r[1], (int, float)) and (r[2] if len(r) > 2 else unit) == unit]

    def scale(v: float) -> int:
        return round(abs(v) * 100) if unit == "yuan" else round(abs(v) * 10)

    big = {"label": card["title"], "value": fmt(card["value"], unit, lang)} if card.get("value") is not None else None
    part = None
    if len(rows) >= 2 and all(len(str(r[0])) in (7, 10) and str(r[0])[4] == "-" for r in rows):
        part = columns(None, [(str(r[0]), scale(r[1])) for r in rows], lang, short=day_label,
                       note=t(lang, "只画出有记录的月份。", "Only months with any are drawn.") if len(str(rows[0][0])) == 7 else None)
        if part:  # the axis names the peak in the answer's own unit
            peak = max(rows, key=lambda r: abs(r[1]))
            part["peak"] = t(lang, f"最高 {day_label(str(peak[0]))} {fmt(peak[1], unit, lang)}",
                             f"Peak {day_label(str(peak[0]))} {fmt(peak[1], unit, lang)}")
    elif len(rows) >= 2:
        part = bars(None, top_rows([{"label": str(r[0]).strip() or "—", "value": scale(r[1]), "show": fmt(r[1], unit, lang),
                                     "color": SERIES[1]} for r in rows[:12]], lang))
    if big is None and part is None:
        return None
    title = None if big else card["title"]
    return chart(title, [part], big=big, aria=card["title"] + (("：" if lang == "zh" else ": ") + big["value"] if big else ""))


def balances(card: dict, lang: str) -> dict | None:
    accounts = card.get("accounts") or []
    if not accounts:
        return None
    big = {"label": t(lang, "存款合计", "Cash total"), "value": money(card["total_fen"]),
           "sub": t(lang, "不含理财", "not counting investments")}
    parts = [{"label": f"{a['name']} {a['number'][-4:]}", "value": a["fen"], "show": money(a["fen"]),
              "color": SERIES[i % len(SERIES)]} for i, a in enumerate(accounts)]
    return chart(None, [split(t(lang, "钱在哪些账户", "Where it is"), parts)], big=big,
                 aria=t(lang, f"存款合计{money(card['total_fen'])}", f"{money(card['total_fen'])} in cash"))


def safe_to_spend(card: dict, lang: str) -> dict:
    left, owed = card["left_fen"], card["owed_fen"]
    day = card.get("until") or ""
    on = f"{int(day[5:7])}月{int(day[8:10])}日" if len(day) >= 10 else ""
    until = (t(lang, f"到 {on} 发工资前", f"until payday ({day[5:10]})") if on else t(lang, "到发工资前", "until payday")) \
        if card.get("payday") else t(lang, "这个月", "this month")
    if left >= 0:
        big = {"label": t(lang, f"{until}可以放心花", f"Safe to spend {until}"), "value": money(left),
               "sub": t(lang, f"{card['days']} 天，平均每天约 {money(card['per_day_fen'])}",
                        f"About {money(card['per_day_fen'])} a day for {card['days']} days")}
    else:
        big = {"label": t(lang, "要付的比余额多", "More is due than you have"), "value": "−" + money(-left), "tone": "bad"}
    whole = split(t(lang, f"活期余额 {money(card['balance_fen'])}", f"Current account {money(card['balance_fen'])}"),
                  [{"label": t(lang, "要付的账单", "Bills coming"), "value": owed, "show": money(owed), "color": AMBER},
                   {"label": t(lang, "可以花的", "Free to spend"), "value": max(left, 0), "show": money(max(left, 0)),
                    "color": GREEN}])
    coming = bars(t(lang, "接下来要付的", "Coming up"), top_rows([
        {"label": f"{c['on'][5:].replace('-', '/')} {c['what']}", "value": c["fen"], "show": money(c["fen"]), "color": AMBER}
        for c in card.get("coming") or []], lang))
    return chart(None, [whole, coming], big=big, aria=f"{big['label']} {big['value']}")


def month_budget(card: dict, lang: str) -> dict | None:
    trip = card.get("trip") or t(lang, "旅行", "trip")
    parts = [
        {"label": t(lang, "固定支出", "Fixed bills"), "value": card["fixed_fen"], "show": money(card["fixed_fen"]), "color": GREY},
        {"label": t(lang, f"{trip}预留", f"{trip} fund"), "value": card.get("trip_fen") or 0,
         "show": money(card.get("trip_fen") or 0), "color": SERIES[1]},
        {"label": t(lang, "存起来", "Savings"), "value": card.get("save_fen") or 0, "show": money(card.get("save_fen") or 0),
         "color": GREEN},
        {"label": t(lang, "可自由花", "Free to spend"), "value": card.get("free_fen") or 0,
         "show": money(card.get("free_fen") or 0), "color": SERIES[2]},
    ]
    whole = split(t(lang, "这个月的钱怎么分", "How this month's money splits"), parts,
                  note=t(lang, f"平均每天可花约 {money(card['per_day_fen'])}", f"About {money(card['per_day_fen'])} a day to spend")
                  if card.get("per_day_fen") else None)
    if whole is None:
        return None
    big = {"label": t(lang, "本月收入", "Income this month"), "value": money(card["income_fen"])}
    return chart(None, [whole], big=big, aria=t(lang, f"本月收入{money(card['income_fen'])}的安排", f"The plan for {money(card['income_fen'])} income"))


def savings_goal(card: dict, lang: str) -> dict | None:
    target, monthly, months = card["target_fen"], card["monthly_fen"], card.get("months") or 0
    now = card.get("now_fen") or 0
    if target <= 0 or months <= 0:
        return None
    saved, points = now, []
    for i in range(months):
        saved = min(target, saved + monthly)
        points.append((str(i + 1), saved))
    steps = columns(t(lang, f"每月存 {money(monthly)}，存到 {money(target)}", f"{money(monthly)} a month up to {money(target)}"),
                    points, lang)
    if steps:
        steps["from"] = t(lang, "第 1 个月", "Month 1")
        steps["to"] = card.get("by", "")[:7]
        steps["peak"] = t(lang, f"{months} 个月存够", f"Reached in {months} months")
    big = {"label": card.get("name") or t(lang, "存钱目标", "Savings goal"), "value": money(target),
           "sub": t(lang, f"{card.get('by', '')[:7]} 前 · 每月 {money(monthly)}", f"by {card.get('by', '')[:7]} · {money(monthly)} a month")}
    saved_now = progress(t(lang, "已存", "Saved so far"), now, target, lang) if now > 0 else None
    return chart(None, [saved_now, steps], big=big,
                 aria=t(lang, f"{big['label']}：每月存{money(monthly)}，{months}个月存够{money(target)}",
                        f"{big['label']}: {money(monthly)} a month, {money(target)} in {months} months"))


def holdings(card: dict, lang: str) -> dict | None:
    items = card.get("items") or []
    if not items:
        return None
    moved = card["gain_fen"]
    big = {"label": t(lang, "理财市值", "Investments now"), "value": money(card["value_fen"]),
           "change": t(lang, f"收益 {signed(moved)}", f"gain {signed(moved)}") if moved else None,
           "tone": "good" if moved > 0 else "bad" if moved < 0 else None}
    parts = [{"label": i["name"], "value": i["value_fen"], "show": money(i["value_fen"]), "color": SERIES[n % len(SERIES)]}
             for n, i in enumerate(items)]
    gains = bars(t(lang, "每只的收益", "Gain on each"), [
        {"label": i["name"], "value": i["gain_fen"], "show": signed(i["gain_fen"]) if i["gain_fen"] else money(0),
         "hint": f"{i['return_pct']:+.2f}%", "color": GREEN if i["gain_fen"] >= 0 else RED} for i in items])
    return chart(None, [split(t(lang, "持仓分布", "What you hold"), parts), gains], big=big,
                 aria=t(lang, f"理财市值{money(card['value_fen'])}", f"{money(card['value_fen'])} invested"))


def product_return(p: dict) -> int:
    return p["yield_bp"] or p["return_1y_bp"]


def compare(card: dict, lang: str) -> dict | None:
    items = card.get("items") or []
    if len(items) < 2:
        return None
    returns = bars(t(lang, "收益（年化或近一年）", "Return (yearly or last year)"), [
        {"label": p["name"], "value": product_return(p), "show": f"{product_return(p) / 100:.2f}%", "hint": f"R{p['risk_level']}",
         "color": SERIES[n % len(SERIES)]} for n, p in enumerate(items)])
    falls = bars(t(lang, "最大回撤（越短越稳）", "Worst fall (shorter is steadier)"), [
        {"label": p["name"], "value": p["max_drawdown_bp"], "show": f"{p['max_drawdown_bp'] / 100:.2f}%" if p["max_drawdown_bp"] else "—",
         "color": RED} for p in items])
    return chart(None, [returns, falls], note=t(lang, "历史数据不代表未来表现。模拟产品，不构成投资建议。",
                                                "Past results don't promise future ones. Simulated products, not advice."),
                 aria=t(lang, "产品对比：收益和最大回撤", "Comparison: return and worst fall"))


def products(card: dict, lang: str) -> dict | None:
    items = card.get("items") or []
    if len(items) < 2:
        return None
    returns = bars(t(lang, "收益（年化或近一年）", "Return (yearly or last year)"), [
        {"label": p["name"], "value": product_return(p), "show": f"{product_return(p) / 100:.2f}%",
         "hint": f"R{p['risk_level']}" + ("" if p.get("suitable") else t(lang, " 超出你的等级", " above your level")),
         "color": SERIES[0] if p.get("suitable") else GREY} for p in items])
    return chart(None, [returns], note=t(lang, "历史数据不代表未来表现。模拟产品，不构成投资建议。",
                                         "Past results don't promise future ones. Simulated products, not advice."),
                 aria=t(lang, "产品收益对比", "Products by return"))


def subscriptions(card: dict, lang: str) -> dict | None:
    active = [s for s in card.get("items") or [] if s["status"] == "active"]
    if not active:
        return None
    def monthly(s: dict) -> int:
        return s["fen"] if s["cycle"] == "monthly" else round(s["fen"] / 12)

    # ranked and drawn by what each costs a month; a yearly one says its yearly price beside it
    per_month = sorted(({"label": s["merchant"], "value": monthly(s), "show": money(monthly(s)) + t(lang, "/月", "/mo"),
                         "hint": None if s["cycle"] == "monthly" else t(lang, f"每年 {money(s['fen'])}", f"{money(s['fen'])} a year"),
                         "color": RED if s.get("new") else SERIES[3]} for s in active), key=lambda r: -r["value"])
    big = {"label": t(lang, "自动扣费，约合每月", "Recurring, about a month"), "value": money(card.get("monthly_fen") or 0),
           "sub": t(lang, f"{len(active)} 项 · 一年约 {money((card.get('monthly_fen') or 0) * 12)}",
                    f"{len(active)} charges · about {money((card.get('monthly_fen') or 0) * 12)} a year")}
    return chart(None, [bars(t(lang, "按每月花费", "By monthly cost"), top_rows(per_month, lang))], big=big,
                 aria=t(lang, f"自动扣费约每月{big['value']}", f"About {big['value']} a month in recurring charges"))


def upcoming(card: dict, lang: str) -> dict | None:
    rows = [{"label": f"{i['on'][5:10].replace('-', '/')} " + (i.get("what") or (i.get("who") if lang == "zh" else i.get("who_en")) or ""),
             "value": i["fen"], "show": money(i["fen"]), "color": AMBER if i["kind"] == "renewal" else SERIES[1]}
            for i in card.get("items") or [] if i.get("fen")]
    if not rows:
        return None
    total = sum(r["value"] for r in rows)
    return chart(None, [bars(t(lang, "接下来要出去的钱", "Money going out soon"), top_rows(rows, lang))],
                 big={"label": t(lang, "合计", "In all"), "value": money(total)},
                 aria=t(lang, f"接下来要出去{money(total)}", f"{money(total)} going out soon"))


def collections(card: dict, lang: str) -> dict | None:
    parts = []
    for c in (card.get("items") or [])[:3]:
        people = c.get("participants") or []
        owed = sum(p.get("share_fen") or 0 for p in people)
        paid = sum(p.get("share_fen") or 0 for p in people if p.get("status") == "paid")
        if owed:
            part = progress(c["title"], paid, owed, lang)
            part["right"] = t(lang, f"{sum(p.get('status') == 'paid' for p in people)}/{len(people)} 人已付",
                              f"{sum(p.get('status') == 'paid' for p in people)} of {len(people)} paid")
            parts.append(part)
    if not parts:
        return None
    return chart(t(lang, "AA 收款进度", "Split bills paid back"), parts, aria=t(lang, "AA 收款进度", "Split bills paid back"))


def transactions(card: dict, lang: str) -> dict | None:
    by: dict[str, int] = {}
    for x in card.get("items") or []:
        if x["fen"] < 0 and x.get("status") == "posted":
            by[x["merchant"]] = by.get(x["merchant"], 0) + -x["fen"]
    if len(by) < 2:
        return None
    rows = [{"label": m, "value": v, "show": money(v), "color": SERIES[1]} for m, v in sorted(by.items(), key=lambda kv: -kv[1])]
    shown = len(card.get("items") or [])
    return chart(None, [bars(t(lang, f"按商户（这 {shown} 笔）", f"By merchant (these {shown})"), top_rows(rows, lang))],
                 aria=t(lang, "按商户的支出", "Spending by merchant"))


PERIOD_WORDS = {"5d": ("近一周", "Past week"), "1m": ("近一个月", "Past month"), "3m": ("近三个月", "Past 3 months"),
                "6m": ("近半年", "Past 6 months"), "1y": ("近一年", "Past year")}


def market_chart(card: dict, lang: str) -> dict | None:
    """A price answer with a separate closing-price chart for every requested instrument."""
    from app import market

    items = card.get("items") or []
    if not items:
        return None
    q = items[0]
    name = q["name"] if lang == "zh" else q["name_en"]
    show = lambda v: market.price_text(v, q["currency"], q["kind"])  # noqa: E731
    # prices follow the market's own colours: in Chinese a rise is red and a fall green (涨红跌绿), so the tone names
    # the colour here, not good or bad news
    rise, fall = ("bad", "good") if lang == "zh" else ("good", "bad")
    rise_hex, fall_hex = (RED, GREEN) if lang == "zh" else (GREEN, RED)
    cap = market.cap_text(q.get("market_cap"), q["currency"], lang)
    state = t(lang, "交易中" if q["open"] else "休市 · 最近收盘价", "open" if q["open"] else "closed · last close")
    big = {"label": name if q["kind"] == "index" else f"{name} {q['symbol']}", "value": show(q["price"]),
           "change": f"{q['change_pct']:+.2f}%", "tone": rise if q["change_pct"] > 0 else fall if q["change_pct"] < 0 else None,
           "sub": " · ".join(x for x in (t(lang, f"市值约 {cap}", f"market cap about {cap}") if cap else None, state) if x)}
    period = PERIOD_WORDS.get(card.get("period") or "1m", PERIOD_WORDS["1m"])
    drawn = line(t(lang, f"{period[0]}收盘价", f"{period[1]}, closing prices"), (card.get("series") or {}).get("points") or [],
                 lang, show=show)
    if drawn:
        drawn["color"] = "red" if (drawn["up"] == (lang == "zh")) else "green"
        if len(items) > 1:
            drawn["title"] = f"{name} · {drawn['title']}"
    extra = []
    histories = {h["symbol"]: h["points"] for h in card.get("histories", [])}
    for other in items[1:]:
        other_name = other["name"] if lang == "zh" else other["name_en"]
        other_show = lambda v, o=other: market.price_text(v, o["currency"], o["kind"])  # noqa: E731
        plot = line(other_name + " · " + t(lang, f"{period[0]}收盘价", f"{period[1]}, closing prices"),
                    histories.get(other["symbol"], []), lang, show=other_show)
        if plot:
            plot["color"] = "red" if (plot["up"] == (lang == "zh")) else "green"
            extra.append(plot)
    others = bars(t(lang, "日涨跌", "On the day"), [
        {"label": (o["name"] if lang == "zh" else o["name_en"]), "value": abs(o["change_pct"]) or 0.01,
         "show": market.price_text(o["price"], o["currency"], o["kind"]), "delta": f"{o['change_pct']:+.2f}%",
         "tone": rise if o["change_pct"] > 0 else fall if o["change_pct"] < 0 else None,
         "color": rise_hex if o["change_pct"] >= 0 else fall_hex} for o in items]) if len(items) > 1 else None
    checked = all(o.get("checked") for o in items)
    source = t(lang, "腾讯证券" + (" · 已与雅虎财经核对" if checked else " · 第二数据源未核对"),
               "Tencent Securities" + (" · checked with Yahoo Finance" if checked else " · not yet confirmed by a second source"))
    when = market.time_text(q.get("at"), q["market"], lang)
    return chart(None, [drawn, *extra, others], big=big, note=f"{source} · {when}" if when else source,
                 aria=t(lang, f"{name}{show(q['price'])}，日涨跌{q['change_pct']:+.2f}%", f"{name} {show(q['price'])}, {q['change_pct']:+.2f}% on the day"))


def stock_positions_chart(card: dict, lang: str) -> dict | None:
    items = [i for i in card.get("items") or [] if i.get("value_fen") is not None]
    if not items:
        return None
    moved = card["gain_fen"]
    big = {"label": t(lang, "股票持仓市值", "Shares now worth"), "value": money(card["value_fen"]),
           "change": t(lang, f"盈亏 {signed(moved)}", f"{signed(moved)} gain or loss") if moved else None,
           "tone": "good" if moved > 0 else "bad" if moved < 0 else None,
           "sub": t(lang, f"成本 {money(card['cost_fen'])} · 合作券商（演示）", f"cost {money(card['cost_fen'])} · partner broker (demo)")}
    name = lambda i: i["name"] if lang == "zh" else i["name_en"]  # noqa: E731
    parts = [{"label": name(i), "value": i["value_fen"], "show": money(i["value_fen"]), "color": SERIES[n % len(SERIES)]}
             for n, i in enumerate(items)]
    gains = bars(t(lang, "每只的盈亏", "Gain or loss on each"), [
        {"label": name(i), "value": i["gain_fen"], "show": signed(i["gain_fen"]) if i["gain_fen"] else money(0),
         "hint": f"{i['gain_fen'] / i['cost_fen'] * 100:+.2f}%" if i["cost_fen"] else None,
         "color": GREEN if i["gain_fen"] >= 0 else RED} for i in items])
    return chart(None, [split(t(lang, "持仓分布", "What you hold"), parts), gains], big=big,
                 aria=t(lang, f"股票持仓市值{money(card['value_fen'])}", f"Shares worth {money(card['value_fen'])}"))


def facts(title: str | None, rows: list[dict], *, note: str | None = None) -> dict | None:
    """rows: mark, text, and optionally hint (shown at the right) and color."""
    rows = [r for r in rows if r.get("text")]
    if not rows:
        return None
    return {"type": "facts", "title": title, "note": note,
            "rows": [{"mark": r.get("mark", "·"), "text": r["text"], "hint": r.get("hint"), "color": r.get("color")} for r in rows]}


def market_analysis_details(card: dict, lang: str) -> dict | None:
    """'Should I buy it?': the price chart, then both sides of the facts (no verdict), then each step the bank took."""
    built = market_chart(card, lang)
    if built is None:
        return None
    rise, fall = (RED, GREEN) if lang == "zh" else (GREEN, RED)
    sides = card.get("sides") or {}
    bull = facts(t(lang, "看多的一面（事实）", "The case for (facts)"), [{"mark": "▲", "text": x, "color": rise} for x in sides.get("bull") or []])
    bear = facts(t(lang, "看空的一面（事实）", "The case against (facts)"), [{"mark": "▼", "text": x, "color": fall} for x in sides.get("bear") or []])
    trace = facts(t(lang, "分析过程", "How the bank worked it out"), [
        {"mark": "✓" if s["ok"] else "✗", "text": f"{s['step']} · {s['who']}：{s['result']}" if lang == "zh" else f"{s['step']} · {s['who']}: {s['result']}",
         "hint": f"{s['ms']:.1f} ms" if s.get("ms") is not None else None, "color": GREEN if s["ok"] else RED} for s in card.get("trace") or []],
        note=t(lang, "两面都只列事实，不下结论；买不买由你决定。", "Both sides are facts only, with no verdict: the decision is yours."))
    return {**built, "parts": [p for p in [*built["parts"], bull, bear, trace] if p]}


def market_analysis_chart(card: dict, lang: str) -> dict | None:
    built = market_chart(card, lang)
    if built is None:
        return None
    from app.market_analysis import fit_lines

    brief = card.get("interpretation")
    if brief:
        takeaway = facts(t(lang, "AI 解读", "AI interpretation"), [
            {"text": brief["takeaway"]}, {"text": brief["reason"]}, {"text": brief["watch"]}],
            note=brief.get("model"))
    else:
        sides = card.get("sides") or {}
        points = (sides.get("bull") or [])[:1] + (sides.get("bear") or [])[:1]
        takeaway = facts(t(lang, "关键证据", "Key evidence"), [{"text": x} for x in points],
                         note=t(lang, "AI 解读暂不可用，以下为计算得到的事实。", "AI interpretation unavailable; showing calculated facts.")
                         if card.get("interpretation_status") == "unavailable" else None)
    fit = card.get("fit")
    wallet = facts(t(lang, f"你的账户 · {card.get('shares')} 股约 {yuan(card.get('cost_fen') or 0)}",
                           f"Your account · {card.get('shares')} shares ≈ {yuan(card.get('cost_fen') or 0)}"),
                   [{"text": x} for x in fit_lines(fit, lang == "zh", yuan)],
                   note=t(lang, "仅模拟交易可继续；不代表风险适合。", "Practice access does not mean suitable." ) if card.get("practice") else None) if fit else None
    parts = [p for p in [takeaway, *built["parts"], wallet] if p]
    if card.get("history_lagging"):
        parts.append(facts(t(lang, "数据日期", "Data date"), [{"text": t(lang,
            f"日线统计截至 {card.get('history_date')}，早于最新报价。",
            f"Daily statistics end on {card.get('history_date')}, before the latest quote.")}]))
    return {**built, "parts": parts, "note": (built.get("note") or "") + t(lang, " · 过往表现不预测未来；投资有风险，不构成投资建议。", " · Past performance is not a forecast. Investing carries risk; not investment advice.")}


def gold_chart(card: dict, lang: str) -> dict | None:
    q = card.get("quote")
    if not q:
        return None
    rise, fall = ("bad", "good") if lang == "zh" else ("good", "bad")
    big = {"label": t(lang, "参考金价", "Reference gold"), "value": f"¥{q['cny_g']:.2f}/" + t(lang, "克", "g"),
           "change": f"{q['change_pct']:+.2f}%", "tone": rise if q["change_pct"] > 0 else fall if q["change_pct"] < 0 else None,
           "sub": t(lang, f"伦敦金 ${q['usd_oz']:,.2f}/盎司 · " + ("交易中" if q["open"] else "休市 · 最近价格"),
                    f"London ${q['usd_oz']:,.2f}/oz · " + ("trading" if q["open"] else "closed · last price"))}
    drawn = line(t(lang, "近三个月 · 元/克", "Last three months · yuan a gram"), card.get("series") or [], lang, show=lambda v: f"¥{v:.2f}")
    if drawn:
        drawn["color"] = "red" if (drawn["up"] == (lang == "zh")) else "green"
    rows = [{"mark": "Au", "text": o["name"],
             "hint": (t(lang, f"¥{o['buy']:.3f}/份", f"¥{o['buy']:.3f}/unit") if o["kind"] == "etf" else
                      t(lang, f"买 ¥{o['buy']:.2f} · 回购 ¥{o['sell']:.2f} · {o['min_g']:g} 克起",
                          f"buy ¥{o['buy']:.2f}/g · back ¥{o['sell']:.2f}/g · minimum {o['min_g']:g} g"))}
            for o in card.get("offers") or []]
    where = facts(t(lang, "在哪买 · 各家价格", "Where to buy · each one's price"), rows,
                  note=t(lang, "黄金价格会波动；黄金不是存款。", "Gold moves in price; it is not a deposit."))
    from app import gold

    checked = t(lang, " · 已与 COMEX 黄金核对", " · checked against COMEX gold") if q.get("checked") else ""
    return chart(None, [drawn, where], big=big, note=t(lang, gold.SOURCE[0], gold.SOURCE[1]) + checked + " · " + gold.time_text(q.get("at"), lang),
                 aria=t(lang, f"参考金价每克{q['cny_g']:.2f}元", f"Reference gold ¥{q['cny_g']:.2f} a gram"))



def savings_plan_chart(card: dict, lang: str) -> dict:
    projection = card.get("projection") or {}
    rows = projection.get("rows") or []
    parts = []
    if card.get("interpretation"):
        brief = card["interpretation"]
        parts.append(facts(t(lang, "小狐的建议", "Foxy’s recommendation"),
                           [{"mark": "·", "text": brief[k]} for k in ("takeaway", "reason", "watch")]))
    if card.get('scenario'):
        scenario, actual = card['scenario'], card['account']
        available = actual.get('available_monthly_fen', actual['surplus_fen'])
        projected = scenario.get('available_monthly_fen', scenario['surplus_fen'])
        parts.append(bars(t(lang, '假设对比 · 扣除已有计划后', 'What-if comparison · after existing plans'), [
            {'label': t(lang, '账户记录', 'Recorded'), 'value': max(0, available), 'show': money(available), 'color': GREEN},
            {'label': t(lang, '开销增加后', 'With higher spending'), 'value': max(0, projected), 'show': money(projected), 'color': AMBER}]))
    if rows:
        points = [[t(lang, "现在", "Now"), card.get("have_fen") or 0]]
        points += [[t(lang, f"第 {r['month']} 月", f"Month {r['month']}"), r["balance_fen"]] for r in rows]
        drawn = line(t(lang, "预计存款余额", "Projected savings balance"), points, lang, show=money)
        # These labels are months, not ISO dates; keep their complete, localized words.
        drawn.update({"from": points[0][0], "to": points[-1][0], "color": "green"})
        parts.append(drawn)
    basis = card.get("basis") or [f"{s['label']}: {money(s['fen'])}" for s in card.get("sources", [])[:3]]
    parts.append(facts(t(lang, "怎么算的 · 你的账户", "How it adds up · your account"),
                       [{"mark": "=", "text": x} for x in basis[:3]]))
    warnings = []
    if card.get("affordable") is False:
        warnings.append(t(lang, "每月存款超出结余，可降低金额或延长时间。", "The monthly amount exceeds your surplus. Reduce it or allow more time."))
    if card.get("reserve_ok") is False:
        warnings.append(t(lang, "存入后应急资金不足，请先保留应急钱。", "This would leave too little emergency cash. Keep that reserve first."))
    if card.get("fixed_excluded"):
        warnings.append(t(lang, "一年内要用钱，选择可随时取出的灵活存款。", "Needed within a year: use a flexible deposit with access any time."))
    if card.get("kind") == "gap":
        warnings.append(t(lang, "目前收支不足，不建议锁定资金。", "Your cash flow is short; no lock-up is suggested."))
    parts.append(facts(None, [{"mark": "!", "text": w, "color": AMBER} for w in warnings]))
    if card.get("options"):
        options = []
        for option in card["options"]:
            action = option.get("action")
            fixed = option["product"] == "FD01"
            say = (t(lang, f"存{option['amount_fen'] / 100:.2f}元定期，{card['months']}个月后旅行用",
                     f"put {option['amount_fen'] / 100:.2f} in a fixed deposit for a trip in {card['months']} months") if fixed else
                   t(lang, f"开一个灵活存款叫{card['goal']}，存{option['amount_fen'] / 100:.2f}元",
                     f"open a flexible deposit called {card['goal']} with {option['amount_fen'] / 100:.2f}"))
            label = option["name"]
            pick = (card.get("interpretation") or {}).get("recommendation")
            if option.get("available") and (pick == option["product"] if pick else option.get("recommended")):
                label += t(lang, " · 小狐建议", " · Foxy suggests")
            estimate = t(lang, f"{option['date']} 预计 {money(option['balance_fen'])}，含利息 {money(option['interest_fen'])}。",
                         f"{option['date']}: estimated {money(option['balance_fen'])}, including {money(option['interest_fen'])} interest.")
            options.append({"label": label, "value": money(option["amount_fen"] if fixed else option["monthly_fen"]),
                            "detail": option["rate"] + " · " + t(lang, "今天一次存入" if fixed else "每月存入", "Lump sum today" if fixed else "Each month"),
                            "hint": estimate + " " + option["pro"] + " " + option["con"] + " " + option["reason"],
                            "actions": [{"label": t(lang, "核对存款", "Review deposit"), "say": say}] if action else []})
        parts.append({"type": "offers", "rows": options})
    idle = card.get("intent") == "idle"
    amount = card.get("lockable_fen") if idle else card.get("monthly_fen")
    title = card.get("goal") or t(lang, "存钱计划", "Savings plan")
    sub = (t(lang, f"期末约 {money(projection['balance_fen'])} · 利息约 {money(projection['interest_fen'])}",
             f"At the end ≈ {money(projection['balance_fen'])} · interest ≈ {money(projection['interest_fen'])}") if projection else
           t(lang, "先保留应急钱和近期账单", "Keep emergency cash and upcoming bills first"))
    built = chart(title, parts, big={"label": t(lang, "可存入" if idle else "每月存", "Available to save" if idle else "Each month"),
                  "value": money(amount or 0), "sub": sub},
                  note=t(lang, "只读估算，不会自动扣款。", "Read-only estimate; no automatic debit. ") + (card.get("assumptions") or ""),
                  aria=title + " · " + money(amount or 0) + " · " + sub)
    if card.get("next") and not card.get("options"):
        built["actions"] = [card["next"]]
    return built


def shortlist_chart(card: dict, lang: str) -> dict:
    items = card.get("items") or []
    rows = []
    for i in items:
        rows.append({"label": f"{i['name']} · {i['symbol']}", "value": money(i["total_fen"]),
                     "detail": t(lang, f"{i['shares']} 股 · 含佣金 · R{i['risk']}", f"{i['shares']} shares · includes commission · R{i['risk']}"),
                     "hint": i.get("time"),
                     "actions": [{"label": t(lang, "分析这只股票", "Analyze"),
                                  "say": t(lang, f"分析{i['symbol']}", f"analyze {i['symbol']}")},
                                 {"label": t(lang, "详情与买入", "Details & buy"), "url": f"/#/stock/{i['symbol']}"}]})
    return chart(t(lang, "符合预算的个股", "Stocks within your budget"),
                 [{"type": "offers", "rows": rows}] if rows else [facts(None, [{"mark": "!", "text": card.get("reason") or t(lang, "暂无匹配", "No matches")}])],
                 big={"label": t(lang, "扣除近期账单和备用金后的筛选预算", "Screening budget after bills and cash buffer"),
                      "value": money(card["available_fen"])},
                 note=t(lang, "按风险等级、最低买入量及持仓集中度筛选，不代表收益预测。股票可能亏损；演示交易。",
                        "Screened by risk, minimum lot and concentration, not predicted returns. Stocks can lose value; demo trades."))


def fund_compare_chart(card: dict, lang: str) -> dict:
    """fund_compare on the phone: each fund with what it follows and its past figures, then the difference, said the
    same way as the bank's reply (actions/funds.py compare_reply): past data, never which one to buy."""
    items = card.get("items") or []

    def pct(v):
        return "—" if v is None else f"{v:+.2f}%"

    rows = [{"label": f"{i['name']} · {i['symbol']}", "value": i["price_text"],
             "detail": t(lang, f"跟踪{i.get('tracks') or i.get('group_name', '')} · {i['manager_name']} · R{i['risk']}",
                         f"Follows {i.get('tracks') or i.get('group_name', '')} · {i['manager_name']} · R{i['risk']}"),
             "hint": t(lang, f"近1年 {pct(i.get('r1y'))} · 最大回撤 {pct(-i['max_dd_1y'] if i.get('max_dd_1y') is not None else None)}",
                       f"1 year {pct(i.get('r1y'))} · worst fall {pct(-i['max_dd_1y'] if i.get('max_dd_1y') is not None else None)}")
                     + (f" · β {i['beta']:.2f}" if i.get("beta") is not None else ""),
             "actions": [{"label": t(lang, "机构、详情与定投", "Providers, details & monthly"), "url": f"/#/fund/{i['symbol']}"}]}
            for i in items]
    tracks = {i.get("tracks") for i in items}
    if len(tracks) == 1 and "" not in tracks and None not in tracks:
        lines = [t(lang, f"跟踪同一个指数（{items[0]['tracks']}），走势几乎一样，主要差在基金公司、规模和价格。",
                   f"Same index ({items[0]['tracks']}): they move almost together; company, size and price differ.")]
    else:
        lines = [t(lang, "跟踪的东西不同，涨跌不会同步：" + "；".join(f"{i['name']}看{i.get('tracks') or i.get('group_name', '')}" for i in items),
                   "They follow different things, so they won't move together: "
                   + "; ".join(f"{i['name']} follows {i.get('tracks') or i.get('group_name', '')}" for i in items))]
    if any(i.get("group") == "overseas" for i in items):
        lines.append(t(lang, "海外 QDII 基金多一层汇率风险，有时会有溢价。", "An overseas (QDII) fund adds currency risk and can trade at a premium."))
    lines.append(t(lang, "这是过去的数据，不代表以后，也不是买哪只的建议。", "Past data, not a forecast, and not advice on which to buy."))
    return chart(t(lang, "基金对比", "Fund comparison"),
                 [{"type": "offers", "rows": rows}, facts(t(lang, "区别", "The difference"), [{"mark": "·", "text": x} for x in lines])],
                 big={"label": t(lang, "对比", "Comparing"), "value": t(lang, f"{len(items)} 只基金", f"{len(items)} funds")},
                 note=t(lang, "基金有风险，历史表现不代表未来收益。", "Funds carry risk. Past performance does not predict future returns."))


def funds_chart(card: dict, lang: str) -> dict:
    if card.get("compare"):
        return fund_compare_chart(card, lang)
    items = card.get("items") or []
    rows = []
    for i in items:
        moved = i.get("change_pct")
        rows.append({"label": f"{i['name']} · {i['symbol']}", "value": i["price_text"],
                     "detail": f"{i['manager_name']} · R{i['risk']} · " + (f"{moved:+.2f}%" if moved is not None else t(lang, "暂无涨跌数据", "Change unavailable")),
                     "hint": (t(lang, "超出你的风险等级", "Above your risk level") if not i["suitable"] else
                              t(lang, f"一手约 {money(i['lot_fen'])}", f"One lot ≈ {money(i['lot_fen'])}") if i.get("lot_fen") else t(lang, "暂无报价", "Quote unavailable")),
                     "actions": [{"label": t(lang, "机构、详情与定投", "Providers, details & monthly"), "url": f"/#/fund/{i['symbol']}"}]})
    return chart(t(lang, "基金与管理人", "Funds & managers"),
                 [{"type": "offers", "rows": rows}] if rows else [facts(None, [{"mark": "—", "text": t(lang, "没有符合条件的基金", "No matching funds")}])],
                 big={"label": t(lang, "符合筛选条件", "Matching your filters"), "value": str(len(items))},
                 note=t(lang, "基金有风险，历史表现不代表未来收益。", "Funds carry risk. Past performance does not predict future returns."))


def invest_plans_chart(card: dict, lang: str) -> dict:
    status = {"active": t(lang, "进行中", "Active"), "paused": t(lang, "已暂停", "Paused"), "stopped": t(lang, "已停止", "Stopped")}
    rows = [{"label": i["name"], "value": money(i["amount_fen"]) + t(lang, "/月", "/month"),
             "detail": f"{i['channel_name']} · {status.get(i['status'], i['status'])}",
             "hint": t(lang, f"已投入 {money(i['invested_fen'])}", f"Invested {money(i['invested_fen'])}") +
                     (t(lang, f" · 下次 {i['next_on']}", f" · next {i['next_on']}") if i["status"] == "active" else "")}
            for i in card.get("items") or []]
    return chart(t(lang, "我的定投", "Regular investments"), [{"type": "offers", "rows": rows}] if rows else [],
                 big={"label": t(lang, "每月计划金额", "Planned each month"), "value": money(card["monthly_fen"])},
                 note=t(lang, "投资有风险。余额或适当性检查不通过时跳过该期。" if rows else "还没有定投，可先查看基金。",
                        "Investments carry risk. A payment is skipped if funds or suitability checks fail." if rows else "No plans yet. Explore funds first."))


def savings_products_chart(card: dict, lang: str) -> dict:
    rows = [{"label": p["name"], "value": p["rate"], "detail": p["term"] + " · " + p["access"],
             "hint": p["example"],
             "actions": [{"label": t(lang, "查看与开立", "Details & open"), "url": "/#/wealth?tab=savings"}]}
            for p in card.get("products") or []]
    return chart(t(lang, "存款选择", "Deposit options"), [{"type": "offers", "rows": rows}],
                 note=t(lang, "演示利率。开立须在银行 App 确认。", "Simulated rates. Opening requires confirmation in the bank app."))


def deposits_chart(card: dict, lang: str) -> dict:
    held = card.get("held") or []
    rows = [{"label": h["name"], "value": money(h["balance_fen"]),
             "detail": h["rate"], "hint": t(lang, f"到期 {h['matures_on']}", f"Matures {h['matures_on']}") if h.get("matures_on") else t(lang, "随时存取", "Access any time")}
            for h in held]
    return chart(t(lang, "我的存款", "Your deposits"), [{"type": "offers", "rows": rows}] if rows else [],
                 big={"label": t(lang, "存款余额", "Deposit balance"), "value": money(sum(h["balance_fen"] for h in held))},
                 note=t(lang, "演示利率。", "Simulated rates."))

def wallet_insight_chart(card: dict, lang: str) -> dict:
    from app.agent.wallet import chart_for
    return chart_for(card, lang)


BUILDERS = {"wallet_insight": wallet_insight_chart, "report": report, "spending": spending, "analysis": analysis, "balances": balances,
            "safe_to_spend": safe_to_spend, "month_budget": month_budget, "savings_goal": savings_goal,
            "holdings": holdings, "compare": compare, "products": products, "subscriptions": subscriptions,
            "upcoming": upcoming, "collections": collections, "transactions": transactions,
            "market": market_chart, "stock_positions": stock_positions_chart, "market_analysis": market_analysis_chart,
            "gold": gold_chart, "savings_plan": savings_plan_chart, "stock_shortlist": shortlist_chart,
            "funds": funds_chart, "invest_plans": invest_plans_chart, "savings_products": savings_products_chart, "deposits": deposits_chart}


def for_card(card: dict | None, lang: str) -> dict | None:
    """The chart for one of an answer's cards, or None when it has nothing worth drawing (a list of cards, a scam
    verdict, an empty month)."""
    build = BUILDERS.get((card or {}).get("type"))
    if build is None:
        return None
    built = build(card, lang)
    if built is None or not (built.get("big") or built.get("parts")):
        return None
    return built


# a plan's figures, drawn on its confirm card before the yes: what a salary split or a savings plan will look like
PREVIEW = {"month_budget": month_budget, "savings_goal": savings_goal}


def preview(action: str, resolved: dict | None, lang: str) -> dict | None:
    build = PREVIEW.get(action)
    return build(resolved, lang) if build and resolved else None

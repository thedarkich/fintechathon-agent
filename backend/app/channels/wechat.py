"""The WeChat assistant channel (simulated): the assistant's answers as a chat app shows them.

"IM 里说，App 里确认": in the chat the customer can ask and plan, but anything that needs a yes is a link that opens the
confirmation card in the bank's own app, where the approval hash, the PIN and the SMS code apply. Chat messages sit on
the chat app's servers, so account and phone numbers are masked and long lists are cut short with a link to the app.
"""

import re
from urllib.parse import urlencode

from app import charts
from app.agent.actions.places import bookable
from app.models import Message

MAX_LINES = 12

# where the app shows the whole of an answer the chat cuts short
PAGES = {"transactions": "/bills", "spending": "/bills", "report": "/bills", "anomalies": "/bills", "analysis": "/bills",
         "balances": "/home", "notifications": "/home", "cards": "/controls", "subscriptions": "/subscriptions",
         "holdings": "/wealth", "products": "/wealth", "compare": "/wealth", "scheduled": "/send", "payees": "/send",
         "collections": "/send", "safe_to_spend": "/home", "subscription_review": "/subscriptions", "upcoming": "/home",
         "market": "/markets", "stock_positions": "/markets", "market_analysis": "/markets", "gold": "/wealth", "funds": "/wealth", "invest_plans": "/wealth",
         "savings_products": "/wealth?tab=savings", "savings_plan": "/wealth?tab=savings", "deposits": "/wealth?tab=savings",
         "stock_shortlist": "/markets", "wallet_insight": "/assistant"}
# the Mini Program's own pages for the same answers (miniprogram/pages): opened there instead of a link to copy
MINI_PROGRAM_PAGES = {"balances": "/pages/accounts/accounts", "safe_to_spend": "/pages/accounts/accounts",
                      "spending": "/pages/spending/spending", "report": "/pages/spending/spending",
                      "payees": "/pages/payees/payees"}


def mask(text: str) -> str:
    """'13971230418' → '139****0418', '6222021203457801' → '****7801'."""
    text = re.sub(r"(?<!\d)(1\d{2})\d{4}(\d{4})(?!\d)", r"\1****\2", text)
    return re.sub(r"(?<!\d)\d{8,19}(?!\d)", lambda m: "****" + m.group(0)[-4:], text)


def masked(chart: dict) -> dict:
    """A chart's words masked like the chat's text (an account number in a label shows its last four digits)."""
    def walk(value):
        if isinstance(value, str):
            return mask(value)
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        return value
    return walk(chart)


def for_chat(text: str) -> str:
    """The app's wording where it points at a card the chat doesn't have."""
    return text.replace("，可在卡片里翻页", "，可在 App 里查看").replace(" pages in the card.", " pages in the app.")


def shorten(text: str, lang: str) -> tuple[str, bool]:
    """A long answer cut for the chat. Two parts are never cut: the last line, where the risk warning or the source
    sits ('不构成投资建议', '理财非存款'), and the bank's own check of whether a share suits the customer (its ✓/✗
    lines, the line that heads them and the verdict after them). The cut comes out of the lines before them."""
    lines = text.splitlines()
    if len(lines) <= MAX_LINES:
        return text, False
    keep = {len(lines) - 1}
    marks = [i for i, line in enumerate(lines[:-1]) if line.startswith(("✓", "✗"))]
    if marks:
        keep |= set(range(max(marks[0] - 1, 0), min(marks[-1] + 2, len(lines))))
    room = max(MAX_LINES - 1 - len(keep), 0)  # one line says how many were left out
    shown = keep | set([i for i in range(len(lines)) if i not in keep][:room])
    rest = len(lines) - len(shown)
    out: list[str] = []
    for i, line in enumerate(lines):
        if i in shown:
            out.append(line)
        elif i == min(set(range(len(lines))) - shown):
            out.append(f"……还有 {rest} 行" if lang == "zh" else f"… {rest} more lines")
    return "\n".join(out), True


def t(lang: str, zh: str, en: str) -> str:
    return zh if lang == "zh" else en


def native_chart(card: dict | None, lang: str) -> dict | None:
    """Mini Program presentation of a bank result. Only display fields reach the phone."""
    kind = (card or {}).get("type")
    items = (card or {}).get("items") or []
    if kind == "cards" and items:
        from app.agent.actions.queries import STATUS

        channels = [("online", "网上支付", "Online"), ("overseas", "境外", "Overseas"),
                    ("atm", "ATM", "ATM"), ("contactless", "闪付", "Contactless")]
        limit_label = t(lang, "日限额", "Daily limit")
        enabled_label = t(lang, "已开通", "Enabled")
        none = t(lang, "无", "None")
        rows = []
        for c in items:
            enabled = [t(lang, zh, en) for key, zh, en in channels if c.get(key)]
            state = t(lang, *STATUS.get(c["status"], ("未知", "Unknown")))
            limit = charts.money(c["daily_limit_fen"])
            # Standard offer fields also display correctly in older Mini Program previews.
            rows.append({"label": c["name"], "value": "•••• " + c["last4"], "detail": f"{limit_label} · {limit}",
                         "hint": f"{state} · {enabled_label}: {', '.join(enabled) or none}",
                         "state": state, "active": c["status"] == "active", "limit": limit, "channels": enabled})
        return charts.chart(None, [{"type": "offers", "layout": "bank_cards", "rows": rows, "limit_label": limit_label,
                                    "channels_label": enabled_label, "none": none}], aria=t(lang, "银行卡", "Cards"))
    if kind == "notifications" and items:
        return charts.chart(None, [{"type": "offers", "layout": "records", "rows": [
            {"label": n["title"], "detail": n["body"], "hint": n["at"][:16].replace("T", " ")} for n in items]}],
            aria=t(lang, "最新通知", "Recent notifications"))
    built = charts.for_card(card, lang)
    if kind == "transactions" and items:
        rows = [{"label": x["merchant"], "value": charts.signed(x["fen"]) if x["fen"] else charts.money(0),
                 "hint": x.get("at", "")[:16].replace("T", " "), "detail": t(lang, "已拒绝", "Declined")
                 if x.get("status") == "declined" else ""} for x in items]
        count = card.get("count", len(rows))
        part = {"type": "offers", "layout": "records", "title": t(lang, f"最近 {len(rows)} 笔 · 共 {count} 笔",
                                               f"Latest {len(rows)} of {count} transactions"), "rows": rows}
        return charts.chart(None, [part, *(built["parts"] if built else [])], aria=t(lang, "交易记录", "Transactions"))
    return built


def replies(messages: list[Message], lang: str, *, mini_program: bool = False) -> list[dict]:
    """What the chat shows for the assistant's messages of one turn. The Mini Program (mini_program) finds places itself
    and has pages of its own for balances, spending and payees; the other chats link into the bank app."""
    out: list[dict] = []
    for m in messages:
        if m.role == "user":
            continue
        full_text = mask(m.text or "")
        text, cut = shorten(for_chat(full_text), lang) if full_text else ("", False)
        rich_web_card = False
        page = None
        own_page = None
        confirm = None
        places = None
        places_card = None
        drawn = []
        choices = []
        for card in m.cards or []:
            if mini_program and (built := native_chart(card, lang)) is not None:
                if card.get("type") == "market_analysis":
                    details = charts.market_analysis_details(card, lang)
                    if details:
                        # The price graph is already visible. Expand just the supporting evidence.
                        evidence = [p for p in details["parts"] if p["type"] == "facts" and p not in built["parts"]]
                        if evidence:
                            built = {**built, "detail_chart": {"parts": evidence}}
                drawn.append((built, card.get("type")))
            if mini_program and card.get("type") in {"desk_report", "subscription_review", "transactions", "cards",
                                                       "receipt_reading", "reservations", "reservation", "anomalies"}:
                rich_web_card = True
            if card.get("type") == "approval":
                confirm = card
            elif card.get("type") == "places":
                # the places are found by the app's own page, with the location the phone shares there (or, in the
                # Mini Program, by the card itself)
                places_card = card if mini_program else None
                places = "/places?" + urlencode({k: v for k, v in (("q", card.get("what")), ("near", card.get("near")),
                                                                   ("party", card.get("party")), ("date", card.get("date")),
                                                                   ("time", card.get("time"))) if v})
            elif card.get("type") == "knowledge":
                sources = "\n" + t(lang, "来源：", "Source: ") + t(lang, "；", "; ").join(mask(s["title"]) for s in card.get("sources", []))
                text += sources
                full_text += sources
            elif card.get("type") == "question" and card.get("options"):
                labels = [o.get("label_zh" if lang == "zh" else "label_en") or str(o.get("value")) for o in card["options"]]
                if mini_program:
                    choices = [{"label": mask(label), "say": str(i + 1)} for i, label in enumerate(labels)]
                else:
                    text += "\n" + t(lang, "回复数字选择：", "Reply with a number:") + "".join(
                        f"\n{i + 1}. {mask(label)}" for i, label in enumerate(labels))
            elif card.get("type") in PAGES:
                page = PAGES[card["type"]]
                own_page = MINI_PROGRAM_PAGES.get(card["type"]) if mini_program else None
        if confirm is not None:
            if mini_program:
                out.extend({"kind": "chart", **masked(chart)} for chart, _ in drawn)
            # the card's own text ('请核对：') is for the app; the chat says where the yes happens
            out.append({"kind": "confirm", "plan_id": confirm["plan_id"], "tier": confirm["tier"],
                        **({"full_text": full_text} if mini_program and full_text else {}),
                        "lines": [mask(s["text"]) for s in confirm["steps"]],
                        "charts": [masked(s["chart"]) for s in confirm["steps"] if s.get("chart")] if mini_program else [],
                        "text": t(lang, "需要你在中联银行 App 里确认：", "This needs your OK in the Central Union Bank app:"),
                        "needs": t(lang, "交易密码 + 短信验证码", "your PIN and an SMS code") if confirm["tier"] == "red"
                        else t(lang, "点一下确认", "one tap to confirm"),
                        "url": f"/#/confirm/{confirm['plan_id']}"})
            continue
        if any(kind == 'wallet_insight' for _, kind in drawn) and not choices:
            # Keep the actual list or answer when the wallet chart is only commentary.
            if any(kind != 'wallet_insight' for _, kind in drawn):
                text = ""
            drawn.sort(key=lambda pair: pair[1] != 'wallet_insight')
        if len(drawn) == 1 and drawn[0][1] in charts.SHORT and text and not choices:
            chart, chart_type = drawn[0]
            lines = text.splitlines()
            if chart_type == "analysis" and len(lines) > 1 and lines[-1].startswith(("（", "(")):
                chart = {**chart, "note": lines[-1].strip("（）()")}
                drawn[0] = (chart, chart_type)
            text = "" if chart.get("big") or chart_type in {"savings_products"} else lines[0]
        if not choices and len(drawn) == 1 and drawn[0][1] in {"cards", "notifications", "transactions"}:
            # Keep the query scope and totals above transactions. The rows carry the individual entries.
            text = text.splitlines()[0] if text and drawn[0][1] == "transactions" else ""
        if text:
            bubble = {"kind": "text", "text": text}
            if mini_program and full_text != text and (cut or not drawn):
                bubble["full_text"] = full_text
            out.append(bubble)
        if drawn and full_text and text != full_text and not (text and cut) and not choices:
            chart, kind = drawn[0]
            drawn[0] = ({**chart, "full_text": full_text}, kind)
        for chart, _ in drawn:
            out.append({"kind": "chart", **masked(chart)})
        if choices:
            out.append({"kind": "choices", "options": choices})
        if places and places_card is not None:
            # the Mini Program runs the search itself (its own location, its own token) and shows the places inline
            out.append({"kind": "places", "bookable": bookable(places_card.get("what") or ""),
                        **{k: places_card.get(k) for k in ("what", "near", "party", "date", "time", "ref")}})
        elif places:
            out.append({"kind": "link", "text": t(lang, "在 App 里看附近的地方、订座 →", "See the places and book in the app →"),
                        "url": f"/#{places}"})
        if rich_web_card and getattr(m, "conversation_id", None):
            out.append({"kind": "link", "text": t(lang, "在银行查看此对话的完整卡片 →", "Open the full card in this bank chat →"),
                        "url": "/#/assistant?" + urlencode({"conversation": m.conversation_id})})
        elif own_page:
            out.append({"kind": "link", "text": t(lang, "查看明细 →", "See the details →"), "page": own_page})
        elif page and (cut or m.cards):
            out.append({"kind": "link", "text": t(lang, "在 App 里查看全部 →", "See it all in the app →"), "url": f"/#{page}"})
    return out

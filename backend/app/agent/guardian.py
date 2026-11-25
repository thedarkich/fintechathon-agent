"""亲情守护 (family guardian): a family member, on their own WeChat, is told at once when the customer meets a scam
script, plans or sends a risky payment, or trips a safety lock, and can protect the account from there.

What a guardian can do is only ever protective: freeze the customer's cards, pause payments through the assistant (a
safety lock the customer lifts with their PIN and an SMS code), or stop a delayed transfer before it arrives. A guardian never sees
balances or transactions, never approves anything, and never moves money anywhere but back to the customer. Each
action is audited and the customer is told who did it.

Alerts are written by fixed code from the bank's own decisions (screening, policy, locks), never by a model.
"""

from datetime import timedelta

from sqlmodel import Session, select

from app import clock
from app.agent import audit
from app.models import (
    Card,
    Guardian,
    GuardianAlert,
    Notification,
    SafetyLock,
    Transfer,
    UserAccount,
    now_iso,
)

PAUSE_REASON = "GUARDIAN_PAUSE"


def active(session: Session, user_id: str) -> list[Guardian]:
    return list(session.exec(select(Guardian).where(Guardian.user_id == user_id, Guardian.revoked_at.is_(None))))


def alert(session: Session, user_id: str, kind: str, title: tuple[str, str], body: tuple[str, str], *,
          plan_id: str | None = None, transfer_id: str | None = None) -> GuardianAlert | None:
    """Tell the customer's guardians, if there are any. The same thing twice within a minute (a retried message, the
    same plan seen again: the same kind and the same words) is told once; a different scam a moment later is told too."""
    if not active(session, user_id):
        return None
    since = (clock.parse(now_iso()) - timedelta(minutes=1)).isoformat()
    recent = session.exec(select(GuardianAlert).where(
        GuardianAlert.user_id == user_id, GuardianAlert.kind == kind, GuardianAlert.at >= since,
        GuardianAlert.plan_id == plan_id, GuardianAlert.transfer_id == transfer_id, GuardianAlert.body == body[0])).first()
    if recent is not None:
        return recent
    row = GuardianAlert(user_id=user_id, kind=kind, title=title[0], title_en=title[1], body=body[0], body_en=body[1],
                        plan_id=plan_id, transfer_id=transfer_id)
    session.add(row)
    session.flush()
    audit.append(session, user_id, "guardian_alert", {"kind": kind, "alert": row.id})
    return row


def excerpt(text: str, limit: int = 36) -> str:
    """The start of what the customer said, for the guardian to recognise it; digits beyond four are hidden."""
    import re

    short = text.strip().replace("\n", " ")
    short = short[:limit] + ("…" if len(short) > limit else "")
    return re.sub(r"\d{5,}", lambda m: m.group(0)[:2] + "*" * (len(m.group(0)) - 4) + m.group(0)[-2:], short)


# --- what a guardian can do: protect, and nothing else ---

def tell_customer(session: Session, guardian: Guardian, key: str, title: tuple[str, str], body: tuple[str, str]) -> None:
    """The customer hears what their guardian did, on the bank app's home and in the Mini Program's chat."""
    if session.exec(select(Notification).where(Notification.user_id == guardian.user_id, Notification.key == key)).first():
        return
    session.add(Notification(user_id=guardian.user_id, key=key, at=now_iso(), kind="guardian", title=title[0],
                             title_en=title[1], body=body[0], body_en=body[1]))


def freeze_cards(session: Session, guardian: Guardian) -> int:
    cards = list(session.exec(select(Card).where(Card.user_id == guardian.user_id, Card.status == "active")))
    if not cards:
        return 0  # nothing to freeze: nothing to tell the customer either
    for card in cards:
        card.status = "frozen"
        session.add(card)
    audit.append(session, guardian.user_id, "guardian_action", {"action": "freeze", "guardian": guardian.label,
                                                                "cards": [c.last4 for c in cards]})
    tell_customer(session, guardian, f"guardian-freeze-{now_iso()[:16]}",
                  (f"{guardian.label}帮你冻结了银行卡", f"Your {en(guardian.label)} froze your cards"),
                  ("为了安全，家人刚刚冻结了你的银行卡。要解冻，请在 App 里说“解冻银行卡”，用交易密码和短信验证码确认。",
                   "To keep you safe, your family just froze your cards. To unfreeze, say “unfreeze my card” in the "
                   "app and confirm with your PIN and an SMS code."))
    return len(cards)


def pause_assistant(session: Session, guardian: Guardian) -> bool:
    if any(lock.reason == PAUSE_REASON and lock.cleared_at is None for lock in
           session.exec(select(SafetyLock).where(SafetyLock.user_id == guardian.user_id))):
        return False
    # payments only: the customer can still ask, check balances and freeze a card; lifted in the bank app with the
    # PIN and an SMS code (api/bank.py unlock)
    session.add(SafetyLock(user_id=guardian.user_id, scope="payments", reason=PAUSE_REASON))
    audit.append(session, guardian.user_id, "lock", {"scope": "payments", "reason": PAUSE_REASON, "by": guardian.label})
    tell_customer(session, guardian, f"guardian-pause-{now_iso()[:16]}",
                  (f"{guardian.label}暂停了小狐付款", f"Your {en(guardian.label)} paused payments through Foxy"),
                  ("家人暂停了小狐付款：现在不能通过小狐转账或付款，查余额、问问题、冻结银行卡都照常。要恢复，在 App 里用交易密码和短信验证码解除。",
                   "Your family paused payments through Foxy: no transfers or payments for now; balances, questions and "
                   "freezing a card work as usual. To resume, lift it in the app with your PIN and an SMS code."))
    return True


def stop_transfer(session: Session, guardian: Guardian, transfer_id: str) -> Transfer:
    from app.bank import transfers

    row = session.get(Transfer, transfer_id)
    if row is None or row.user_id != guardian.user_id:
        raise LookupError(transfer_id)
    user = session.get(UserAccount, guardian.user_id)
    transfers.cancel(session, row, clock.now(session, user.id))  # money back to the customer's own account only
    audit.append(session, guardian.user_id, "guardian_action", {"action": "cancel", "guardian": guardian.label,
                                                                "transfer": row.id})
    tell_customer(session, guardian, f"guardian-cancel-{row.id}",
                  (f"{guardian.label}帮你撤销了一笔转账", f"Your {en(guardian.label)} stopped a transfer"),
                  (f"给 {row.payee_name} 的 ¥{row.amount_fen / 100:,.2f} 还没到账，家人帮你撤销了，钱已回到你的账户。",
                   f"The ¥{row.amount_fen / 100:,.2f} to {row.payee_name_en} hadn't arrived; your family stopped it and "
                   f"the money is back in your account."))
    return row


LABELS_EN = {"儿子": "son", "女儿": "daughter", "配偶": "partner", "老伴": "partner", "家人": "family", "孙子": "grandson",
             "孙女": "granddaughter"}


def en(label: str) -> str:
    return LABELS_EN.get(label, "family")

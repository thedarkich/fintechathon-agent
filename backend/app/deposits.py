"""Smart Savings: two simulated deposits and the code that settles them (docs: Foxy Smart Savings PRD, V1.0, 27 Nov).

- FD01 fixed deposit: one contract per placement, 12 calendar months at 5.00% simple a year, interest paid with the
  principal at maturity, no early access. The maturity is the anniversary, or the month's last day when the
  anniversary doesn't exist (29 Feb → 28 Feb). Repricing changes new contracts only: each contract keeps its rate.
- FL01 flexible deposit: named accounts, top-ups and withdrawals any time. 0.10% a month: each month's interest is the
  sum of the account's closing balances that month × 0.001 ÷ the month's days, rounded half up to the fen once, and
  credited after the month closes, so it earns from the next month.

Each simulated business day closes in Asia/Shanghai; missed closes and maturities are caught up in order. Every
interest or maturity posting has a key (holding, business date, event) that can be written once only, so a retry,
two requests at once or a catch-up never pays twice. The rates are simulated competition parameters, not offers.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import clock
from app.bank import ledger
from app.clock import CST
from app.models import (
    BankAccount,
    DepositClose,
    DepositContract,
    DepositPosting,
    FlexibleDeposit,
    Txn,
)


@dataclass(frozen=True)
class Product:
    code: str
    version: str  # the terms a contract or account is opened on; an approval is bound to it
    kind: str  # fixed | flexible
    name: tuple[str, str]
    rate: tuple[str, str]  # the rate as shown, with its period
    annual_bp: int = 0  # fixed: simple annual rate, basis points
    months: int = 0  # fixed: the term
    monthly_rate: Decimal = Decimal(0)  # flexible


FD01 = Product("FD01", "FD01-2026-11", "fixed", ("定期存款", "Fixed deposit"), ("年利率 5.00%（单利）", "5.00% a year (simple)"),
               annual_bp=500, months=12)
FL01 = Product("FL01", "FL01-2026-11", "flexible", ("灵活存款", "Flexible deposit"),
               ("月利率 0.10%（约合年 1.20%，按月复利约 1.2066%）", "0.10% a month (1.20% a year simple, about 1.2066% compounded monthly)"),
               monthly_rate=Decimal("0.001"))
CATALOGUE = {p.code: p for p in (FD01, FL01)}
SIMULATED = ("利率为比赛设定的演示参数，不是真实报价。", "The rates are simulated parameters set for the competition, not real offers.")
CATCH_UP_DAYS = 800  # the most days one settlement run closes (the demo clock can jump far)


def fen(value: Decimal) -> int:
    """Exact decimal to fen, half up, once."""
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def maturity(opened: date, months: int = 12) -> date:
    """The anniversary, or the last day of that month when it doesn't exist (clock.add_months clamps)."""
    return clock.add_months(opened, months)


def fixed_interest(principal_fen: int, annual_bp: int) -> int:
    return fen(Decimal(principal_fen) * annual_bp / 10_000)


def month_interest(closing_balances_fen: list[int], days_in_month: int, rate: Decimal = FL01.monthly_rate) -> int:
    return fen(Decimal(sum(closing_balances_fen)) * rate / days_in_month)


def projection(opening_fen: int, monthly_fen: int, months: int, rate: Decimal = FL01.monthly_rate) -> dict:
    """An illustration, not a schedule: the opening amount and every contribution go in on a month's first day (the
    first on opening day), the balance stays put all month, and the month's interest is credited after it closes."""
    balance = opening_fen
    rows = []
    for m in range(1, months + 1):
        balance += monthly_fen
        interest = fen(Decimal(balance) * rate)
        balance += interest
        rows.append({"month": m, "interest_fen": interest, "balance_fen": balance})
    principal = opening_fen + monthly_fen * months
    return {"rows": rows, "principal_fen": principal, "balance_fen": balance, "interest_fen": balance - principal}


# --- settlement, driven by the bank's simulated clock ---


def day_end(day: date) -> str:
    return clock.iso(datetime.combine(day, time(23, 59, 59), CST))


def balance_at_close(session: Session, account: BankAccount, day: date) -> int:
    """The account's balance when that day closed: today's balance less everything posted after it."""
    later = session.exec(select(func.coalesce(func.sum(Txn.amount_fen), 0)).where(
        Txn.account_id == account.id, Txn.status == "posted", Txn.at > day_end(day))).one()
    return account.balance_fen - int(later)


def post_once(session: Session, user_id: str, holding_id: str, business_date: date, event: str, amount_fen: int) -> DepositPosting | None:
    """Claim the posting key first; if it is taken (a retry, or two runs at once) nothing is posted again."""
    row = DepositPosting(user_id=user_id, holding_id=holding_id, business_date=business_date.isoformat(), event=event,
                         amount_fen=amount_fen)
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        return None
    return row


def settle_flexible(session: Session, row: FlexibleDeposit, today: date) -> int:
    """Close every finished day since the last close, and post each finished month's interest. Returns days closed."""
    account = session.get(BankAccount, row.account_id)
    if account is None:
        return 0
    start = date.fromisoformat(row.closed_through) + timedelta(days=1) if row.closed_through else date.fromisoformat(row.opened_on)
    closed = 0
    day = start
    while day < today and closed < CATCH_UP_DAYS:
        if session.exec(select(DepositClose).where(DepositClose.account_id == account.id, DepositClose.day == day.isoformat())).first() is None:
            session.add(DepositClose(user_id=row.user_id, account_id=account.id, day=day.isoformat(),
                                     balance_fen=balance_at_close(session, account, day)))
            session.flush()
        if day.day == calendar.monthrange(day.year, day.month)[1]:
            post_month(session, row, account, day)
        row.closed_through = day.isoformat()
        day += timedelta(days=1)
        closed += 1
    session.add(row)
    return closed


def post_month(session: Session, row: FlexibleDeposit, account: BankAccount, month_end: date) -> None:
    first = month_end.replace(day=1)
    closes = session.exec(select(DepositClose.balance_fen).where(
        DepositClose.account_id == account.id, DepositClose.day >= first.isoformat(), DepositClose.day <= month_end.isoformat())).all()
    interest = month_interest(list(closes), month_end.day)
    posting = post_once(session, row.user_id, row.id, month_end, "interest", interest)
    if posting is None or not interest:
        return
    when = datetime.combine(month_end + timedelta(days=1), time(0, 5), CST)  # after the month closes
    txn = ledger.credit(session, account, interest, when=when, kind="interest", counterparty="中联银行",
                        memo=f"{month_end:%Y-%m} 灵活存款利息", category="income")
    posting.txn_id = txn.id
    session.add(posting)


def settle_fixed(session: Session, contract: DepositContract, today: date) -> bool:
    """At the start of the maturity date: the principal and the interest go back to the owner's current account and the
    contract closes. Returns whether it paid."""
    matures = date.fromisoformat(contract.matures_on)
    if contract.status != "open" or today < matures:
        return False
    posting = post_once(session, contract.user_id, contract.id, matures, "maturity", contract.principal_fen + contract.interest_fen)
    if posting is None:
        return False
    holding = session.get(BankAccount, contract.account_id)
    checking = ledger.checking(session, contract.user_id)
    when = datetime.combine(matures, time(0, 1), CST)
    ledger.move(session, holding, checking, contract.principal_fen, when=when, memo="定期存款到期，本金回到活期")
    txn = ledger.credit(session, checking, contract.interest_fen, when=when, kind="interest", counterparty="中联银行",
                        memo="定期存款到期利息", category="income")
    holding.status = "closed"
    session.add(holding)
    contract.status, contract.paid_txn_id = "matured", txn.id
    session.add(contract)
    posting.txn_id = txn.id
    session.add(posting)
    return True


def settle(session: Session, user_id: str, today: date) -> dict:
    """Everything due up to the start of `today`, in date order: flexible closes and month interest, then maturities."""
    done = {"closed_days": 0, "matured": 0}
    for row in session.exec(select(FlexibleDeposit).where(FlexibleDeposit.user_id == user_id, FlexibleDeposit.status == "open")).all():
        done["closed_days"] += settle_flexible(session, row, today)
    for contract in session.exec(select(DepositContract).where(DepositContract.user_id == user_id, DepositContract.status == "open")
                                 .order_by(DepositContract.matures_on)).all():
        done["matured"] += settle_fixed(session, contract, today)
    return done


def accrued_this_month(session: Session, row: FlexibleDeposit, today: date) -> int:
    """What the current month has earned so far from its closed days (an estimate shown to the customer; posted at month end)."""
    first = today.replace(day=1)
    closes = session.exec(select(DepositClose.balance_fen).where(
        DepositClose.account_id == row.account_id, DepositClose.day >= first.isoformat(), DepositClose.day < today.isoformat())).all()
    return month_interest(list(closes), calendar.monthrange(today.year, today.month)[1])

"""One-click demo accounts that nobody can reach any more are removed whole.

A demo account has a random password nobody knows: once its session ends (demo sessions last DEMO_KEEP_HOURS) no one
can sign in to it again, yet each one keeps about a megabyte of seeded bank data. Without this, a script pressing the
demo button would fill the disk. Removed only when all of these hold: it is a demo account (the flag and the
@demo.invalid address), it was opened more than DEMO_KEEP_HOURS ago, no session of it is still valid, and no phone
(Mini Program) or family guardian is still linked to it. Registered accounts are never touched. The audit log is a
chain per customer, so removing one demo account's entries leaves every other chain whole."""

import logging
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlmodel import Session, SQLModel

from app.models import ChannelLink, Guardian, UserAccount, UserSession

log = logging.getLogger(__name__)

DEMO_DOMAIN = "@demo.invalid"
BATCH = 500


def unreachable(session: Session, keep_hours: int, now: float | None = None, limit: int = BATCH) -> list[str]:
    now = time.time() if now is None else now
    opened_before = datetime.fromtimestamp(now - keep_hours * 3600, UTC).isoformat()
    found = []
    candidates = session.execute(select(UserAccount.id).where(
        UserAccount.demo.is_(True), UserAccount.email.endswith(DEMO_DOMAIN), UserAccount.created_at < opened_before,
    ).order_by(UserAccount.created_at).limit(limit * 4)).scalars().all()
    for user_id in candidates:
        if session.execute(select(UserSession.token_hash).where(UserSession.user_id == user_id,
                                                             UserSession.expires_at > int(now))).first():
            continue
        if session.execute(select(ChannelLink.id).where(ChannelLink.user_id == user_id, ChannelLink.revoked_at.is_(None))).first():
            continue
        if session.execute(select(Guardian.id).where(Guardian.user_id == user_id, Guardian.revoked_at.is_(None))).first():
            continue
        found.append(user_id)
        if len(found) >= limit:
            break
    return found


def remove(session: Session, user_id: str, data_dir: Path) -> None:
    """Every row of one demo account, in every table that has a user_id, and its upload previews on disk."""
    user = session.get(UserAccount, user_id)
    if user is None or not user.demo or not user.email.endswith(DEMO_DOMAIN):
        raise ValueError("only a demo account can be removed")
    uploads = (data_dir / "uploads" / user_id).resolve()
    if uploads.is_relative_to((data_dir / "uploads").resolve()) and uploads.is_dir():
        shutil.rmtree(uploads, ignore_errors=True)
    for table in SQLModel.metadata.sorted_tables:
        if "user_id" in table.c:
            session.execute(delete(table).where(table.c.user_id == user_id))
    session.execute(delete(UserAccount.__table__).where(UserAccount.__table__.c.id == user_id))


def prune(engine, keep_hours: int, data_dir: Path, now: float | None = None) -> int:
    """Removes up to BATCH unreachable demo accounts, one transaction each so the bank keeps answering meanwhile."""
    with Session(engine) as session:
        ids = unreachable(session, keep_hours, now)
    removed = 0
    for user_id in ids:
        with Session(engine) as session:
            try:
                remove(session, user_id, data_dir)
                session.commit()
                removed += 1
            except Exception:
                session.rollback()
                log.exception("could not remove an unreachable demo account")
    if removed:
        log.info("removed %d unreachable demo accounts", removed)
    return removed

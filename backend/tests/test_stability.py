"""The scheduler ticks only customers seen recently (runtime.active_users): on the live demo server a hundred idle demo
customers made every tick take seconds, slowing every request and once making one wait past the database's lock
timeout. Anyone idle catches up on the first tick after they come back."""

import time

from sqlmodel import Session, select

from app import runtime as runtime_module
from app.agent import scheduler
from app.models import UserAccount


def ticked(bank, monkeypatch) -> list[str]:
    calls = []
    monkeypatch.setattr(scheduler, "tick", lambda session, user, lang="zh": calls.append(user.id))
    bank.runtime.tick_all()
    return calls


def test_only_customers_seen_recently_are_ticked(bank, monkeypatch):
    bank.get("/api/me")  # any signed-in request counts
    with Session(bank.runtime.engine) as session:
        me = session.exec(select(UserAccount)).first().id
    assert ticked(bank, monkeypatch) == [me]
    bank.runtime.seen[me] = time.time() - runtime_module.ACTIVE_SECONDS - 1  # idle for longer than the window
    assert ticked(bank, monkeypatch) == []
    assert me not in bank.runtime.seen  # forgotten, so the map can't grow without end
    bank.get("/api/me")  # back again: ticked again
    assert ticked(bank, monkeypatch) == [me]


def test_a_guardian_watching_keeps_the_parent_ticking(bank, monkeypatch):
    from test_guardian import linked_son

    son, headers = linked_son(bank)
    with Session(bank.runtime.engine) as session:
        mom = session.exec(select(UserAccount)).first().id
    bank.runtime.seen.clear()
    assert son.get("/api/channels/miniprogram/guardian/alerts", headers=headers).status_code == 200
    assert ticked(bank, monkeypatch) == [mom]  # a delayed transfer the son might stop keeps settling on time

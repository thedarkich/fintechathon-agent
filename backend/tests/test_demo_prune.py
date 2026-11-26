"""One-click demo accounts nobody can reach any more are removed whole; everything else stays."""

import time

from conftest import CUSTOMER, ORIGIN, settings
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, select

from app.agent import audit
from app.bank import demo_prune
from app.main import create_app
from app.models import ChannelLink, Txn, UserAccount, UserSession
from app.runtime import Runtime

DAY = 86400


def bank(tmp_path):
    runtime = Runtime(settings(tmp_path), background=False)
    return runtime, TestClient(create_app(runtime=runtime))


def demo(client, device):
    """A demo account in a browser of its own (one cookie jar each: a second start would sign the first one out)."""
    response = TestClient(client.app).post("/api/demo/start", json={}, headers={**ORIGIN, "X-Device-Id": device})
    assert response.status_code == 201, response.text
    return response.json()["user"]["id"]


def rows_of(runtime, user_id):
    """How many rows any table still holds for this customer."""
    with Session(runtime.engine) as session:
        total = 0
        for table in SQLModel.metadata.sorted_tables:
            column = table.c.get("user_id") if "user_id" in table.c else table.c.get("id") if table.name == "useraccount" else None
            if column is not None:
                total += len(session.exec(select(column).where(column == user_id)).all())
        return total


def test_a_demo_session_lasts_the_keep_hours_not_a_week(tmp_path):
    runtime, client = bank(tmp_path)
    with client:
        response = client.post("/api/demo/start", json={}, headers=ORIGIN)
        cookie = response.headers["set-cookie"]
        assert f"Max-Age={48 * 3600}" in cookie
        user_id = response.json()["user"]["id"]
        with Session(runtime.engine) as session:
            expires = session.exec(select(UserSession.expires_at).where(UserSession.user_id == user_id)).one()
        assert abs(expires - (time.time() + 48 * 3600)) < 60
        # a registered account still gets the full session
        response = client.post("/api/register", json=CUSTOMER, headers=ORIGIN)
        assert f"Max-Age={168 * 3600}" in response.headers["set-cookie"]


def test_an_unreachable_demo_account_is_removed_whole_and_nothing_else(tmp_path):
    runtime, client = bank(tmp_path)
    with client:
        gone = demo(client, "device-a")
        signed_in = demo(client, "device-b")
        phone = demo(client, "device-c")
        registered = client.post("/api/register", json=CUSTOMER, headers=ORIGIN).json()["user"]["id"]
        later = time.time() + 3 * DAY
        with Session(runtime.engine) as session:
            # device-a's session ran out; device-b signed in again (still valid); device-c's phone is still linked
            for row in session.exec(select(UserSession)).all():
                row.expires_at = int(later + DAY) if row.user_id in (signed_in, registered) else int(later - 1)
                session.add(row)
            session.add(ChannelLink(user_id=phone, channel="wechat", openid="dev-x", token_hash="h" * 64))
            user = session.get(UserAccount, registered)
            user.created_at = "2020-01-01T00:00:00+00:00"  # old, and no live session either: still never removed
            session.add(user)
            for row in session.exec(select(UserSession).where(UserSession.user_id == registered)).all():
                row.expires_at = int(later - 1)
                session.add(row)
            session.commit()
        assert rows_of(runtime, gone) > 100  # seeded transactions, cards, payees, audit entries…
        before = {uid: rows_of(runtime, uid) for uid in (signed_in, phone, registered)}

        assert demo_prune.prune(runtime.engine, 48, runtime.settings.data_dir, now=later) == 1
        assert rows_of(runtime, gone) == 0
        assert {uid: rows_of(runtime, uid) for uid in (signed_in, phone, registered)} == before
        with Session(runtime.engine) as session:
            for uid in (signed_in, phone, registered):
                assert audit.verify(session, uid)["ok"]
            assert session.exec(select(Txn).where(Txn.user_id == signed_in)).first() is not None
        # nothing more to remove on the next run
        assert demo_prune.prune(runtime.engine, 48, runtime.settings.data_dir, now=later) == 0


def test_a_new_demo_account_is_kept_even_without_a_session(tmp_path):
    runtime, client = bank(tmp_path)
    with client:
        fresh = demo(client, "device-a")
        with Session(runtime.engine) as session:
            for row in session.exec(select(UserSession)).all():
                session.delete(row)
            session.commit()
        assert demo_prune.prune(runtime.engine, 48, runtime.settings.data_dir, now=time.time() + 3600) == 0
        assert rows_of(runtime, fresh) > 0


def test_remove_refuses_a_registered_account(tmp_path):
    runtime, client = bank(tmp_path)
    with client:
        registered = client.post("/api/register", json=CUSTOMER, headers=ORIGIN).json()["user"]["id"]
        with Session(runtime.engine) as session:
            try:
                demo_prune.remove(session, registered, runtime.settings.data_dir)
            except ValueError:
                pass
            else:
                raise AssertionError("a registered account was removed")
            session.rollback()
        assert rows_of(runtime, registered) > 0

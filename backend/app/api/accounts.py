"""Customer accounts: email/password sign-in with durable, hashed session cookies.

Sign-up also sets the 6-digit transaction PIN and opens the customer's own simulated bank.
"""

import asyncio
import hashlib
import hmac
import re
import secrets
import time
import unicodedata
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app import clock
from app.agent import audit
from app.api.security import (
    cookie_name,
    hash_private,
    problem,
    refuse_other_sites,
    session_digest,
    session_token,
    session_user_id,
)
from app.bank.demo_prune import DEMO_DOMAIN
from app.bank.seed import remind_now, seed_customer
from app.models import RateBucket, UserAccount, UserSession

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32, "maxmem": 64 * 1024 * 1024}
LOGIN_WINDOW = 900
# Demo accounts are sandboxes for judges and visitors: the PIN is shown on screen, so it protects nothing
# real. Strong verification still runs in full (PIN plus a one-time code or a passkey).
DEMO_PIN = "135790"

router = APIRouter(prefix="/api")


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=128)


class Registration(Credentials):
    name: str = Field(min_length=2, max_length=60)
    pin: str = Field(pattern=r"^\d{6}$")


class AccountView(BaseModel):
    id: str
    name: str
    email: str
    phone: str
    operator: bool = False
    has_pin: bool = True
    demo: bool = False
    demo_pin: str | None = None


class DemoStart(BaseModel):
    lang: Literal["zh", "en"] = "zh"


class AccountResponse(BaseModel):
    user: AccountView


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${digest.hex()}"


def verify_password(stored: str, password: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        params = {"n": int(n), "r": int(r), "p": int(p), "dklen": len(digest) // 2, "maxmem": SCRYPT["maxmem"]}
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **params)
    except ValueError:
        return False
    return hmac.compare_digest(actual.hex(), digest)


# Unknown emails still pay for one scrypt, so response time does not reveal which accounts exist.
UNKNOWN_ACCOUNT = hash_password(secrets.token_urlsafe(16))


def weak_pin(pin: str) -> bool:
    return len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210"


def normalize_email(value: str) -> str:
    email = unicodedata.normalize("NFKC", value).strip().lower()
    if len(email) > 254 or not EMAIL.match(email):
        raise problem(422, "Enter a valid email address.", "请输入有效的邮箱地址。")
    return email


def clean_name(value: str) -> str:
    name = " ".join(unicodedata.normalize("NFKC", value).split())
    if not 2 <= len(name) <= 60 or any(unicodedata.category(c).startswith("C") for c in name):
        raise problem(422, "Use 2–60 characters for your name.", "姓名需为 2–60 个字符。")
    return name


def view(user: UserAccount) -> AccountView:
    return AccountView(id=user.id, name=user.name, email=user.email, operator=user.operator,
                       phone=user.phone[:3] + "****" + user.phone[-4:] if user.phone else "",
                       has_pin=bool(user.pin_hash), demo=bool(user.demo), demo_pin=DEMO_PIN if user.demo else None)


def throttle(request: Request, limits, *, count: bool = True):
    """Durable fixed-window counters. Identities are stored hashed. With count=False the limits are only checked
    (the attempt is counted later, e.g. only if it fails)."""
    limit(request.app.state.runtime, limits, count=count)


def limit(runtime, limits, *, count: bool = True):
    """throttle() for callers without an HTTP request (the WeCom bot)."""
    salt = runtime.settings.ip_hash_salt.get_secret_value() or runtime.fallback_salt
    count_attempt = count
    now = int(time.time())
    with runtime.engine.connect() as conn:
        conn.execute(text("BEGIN IMMEDIATE"))
        try:
            conn.execute(delete(RateBucket).where(RateBucket.expires_at <= now))
            for scope, identity, seconds, limit in limits:
                key = f"{scope}:{now // seconds}:{hash_private(identity, salt)}"
                count = conn.execute(select(RateBucket.count).where(RateBucket.key == key)).scalar_one_or_none() or 0
                if count >= limit:
                    raise problem(429, "Too many attempts. Wait and try again.", "尝试过于频繁，请稍后再试。")
                if not count_attempt:
                    continue
                conn.execute(
                    insert(RateBucket).values(key=key, count=count + 1, expires_at=(now // seconds + 1) * seconds)
                    .on_conflict_do_update(index_elements=["key"], set_={"count": count + 1})
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def client_ip(request: Request) -> str:
    """The visitor's address. Behind the proxy it is the last X-Forwarded-For entry, the one the proxy appends;
    otherwise the connection's own address, so a client-supplied header is never trusted."""
    if request.app.state.runtime.settings.behind_proxy:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else ""


def ip_limits(request: Request, scope: str, seconds: int, limit: int):
    """A per-address limit next to the per-device one, which a script could dodge by changing its device id.
    Generous: many people can share one address (a venue's Wi-Fi, a campus, a mobile carrier's shared address)."""
    ip = client_ip(request)
    return [(scope, ip, seconds, limit)] if ip else []


def device_key(request: Request) -> str | None:
    """This browser's device id (X-Device-Id, a random id the app keeps), hashed: who asked for a verification code."""
    device = request.headers.get("x-device-id", "")
    if not 0 < len(device) <= 64:
        return None
    runtime = request.app.state.runtime
    return hash_private(device, runtime.settings.ip_hash_salt.get_secret_value() or runtime.fallback_salt)


def device_limits(request: Request, scope: str, seconds: int, limit: int):
    device = request.headers.get("x-device-id", "")
    return [(scope, device, seconds, limit)] if 0 < len(device) <= 64 else []


def end_session(request: Request):
    token = session_token(request)
    if token:
        with Session(request.app.state.runtime.engine) as session:
            session.execute(delete(UserSession).where(UserSession.token_hash == session_digest(token)))
            session.commit()


def start_session(request: Request, response: Response, user_id: str, *, hours: int | None = None):
    settings = request.app.state.runtime.settings
    end_session(request)  # never keep a session identifier chosen before sign-in
    token = secrets.token_urlsafe(32)
    ttl = min(settings.session_ttl_hours, hours or settings.session_ttl_hours) * 3600
    now = int(time.time())
    with Session(request.app.state.runtime.engine) as session:
        session.execute(delete(UserSession).where(UserSession.expires_at <= now))
        session.add(UserSession(token_hash=session_digest(token), user_id=user_id, expires_at=now + ttl))
        session.commit()
    response.set_cookie(cookie_name(settings), token, max_age=ttl, path="/", httponly=True, samesite="strict",
                        secure=settings.public_base_url.startswith("https://"))


@router.post("/register", status_code=201, response_model=AccountResponse, dependencies=[Depends(refuse_other_sites)])
async def register(request: Request, response: Response, body: Registration):
    throttle(request, [("register-global", "global", 60, 20), *device_limits(request, "register-device", 3600, 10),
                       *ip_limits(request, "register-ip", 3600, 100)])
    email, name = normalize_email(body.email), clean_name(body.name)
    if weak_pin(body.pin):
        raise problem(422, "Choose a PIN that is not repeated or sequential digits.", "交易密码不能是重复或连续数字。")
    password_hash, pin_hash = await asyncio.gather(asyncio.to_thread(hash_password, body.password),
                                                   asyncio.to_thread(hash_password, body.pin))
    with Session(request.app.state.runtime.engine) as session:
        user = UserAccount(email=email, name=name, password_hash=password_hash, pin_hash=pin_hash)
        session.add(user)
        try:
            session.flush()
        except IntegrityError:
            raise problem(409, "This email already has an account. Sign in instead.", "该邮箱已注册，请直接登录。") from None
        seed_customer(session, user, clock.now(session, user.id))
        audit.append(session, user.id, "account_opened", {"seeded": True})
        remind_now(session, user, clock.now(session, user.id))
        session.commit()
        result = view(user)
    start_session(request, response, result.id)
    return {"user": result}


@router.post("/demo/start", status_code=201, response_model=AccountResponse, dependencies=[Depends(refuse_other_sites)])
async def demo_start(request: Request, response: Response, body: DemoStart):
    """One click into a fresh simulated bank: no email or password to invent, the same rules as everyone."""
    settings = request.app.state.runtime.settings
    if not (settings.demo_tools_enabled and settings.demo_accounts_enabled):
        raise problem(403, "Demo accounts are turned off here. Sign in or create an account instead.",
                      "这里没有开放演示账户，请登录或注册账户。")
    throttle(request, [("demo-global", "global", 3600, 300), *device_limits(request, "demo-device", 3600, 20),
                       *ip_limits(request, "demo-ip", 3600, 200)])
    password_hash, pin_hash = await asyncio.gather(asyncio.to_thread(hash_password, secrets.token_urlsafe(24)),
                                                   asyncio.to_thread(hash_password, DEMO_PIN))
    with Session(request.app.state.runtime.engine) as session:
        user = UserAccount(email=f"demo-{secrets.token_hex(8)}{DEMO_DOMAIN}", name="李明" if body.lang == "zh" else "Li Ming",
                           password_hash=password_hash, pin_hash=pin_hash, demo=True)
        session.add(user)
        session.flush()
        seed_customer(session, user, clock.now(session, user.id), settings.demo_risk_level)
        audit.append(session, user.id, "account_opened", {"seeded": True, "demo": True})
        remind_now(session, user, clock.now(session, user.id))
        session.commit()
        result = view(user)
    start_session(request, response, result.id, hours=settings.demo_keep_hours)
    return {"user": result}


@router.post("/login", response_model=AccountResponse, dependencies=[Depends(refuse_other_sites)])
async def login(request: Request, response: Response, body: Credentials):
    email = normalize_email(body.email)
    throttle(request, [("login-global", "global", 60, 120), ("login-email", email, LOGIN_WINDOW, 10),
                       *device_limits(request, "login-device", LOGIN_WINDOW, 30)])
    # per address only failed attempts count: people sharing one address can still sign in, a guesser cannot go on
    address = ip_limits(request, "login-ip", LOGIN_WINDOW, 60)
    throttle(request, address, count=False)
    with Session(request.app.state.runtime.engine) as session:
        user = session.execute(select(UserAccount).where(UserAccount.email == email)).scalar_one_or_none()
        stored = user.password_hash if user else UNKNOWN_ACCOUNT
        result = view(user) if user else None
    if not await asyncio.to_thread(verify_password, stored, body.password) or result is None:
        throttle(request, address)
        raise problem(401, "Email or password is incorrect.", "邮箱或密码不正确。")
    start_session(request, response, result.id)
    return {"user": result}


@router.post("/logout", dependencies=[Depends(refuse_other_sites)])
async def logout(request: Request, response: Response):
    end_session(request)
    settings = request.app.state.runtime.settings
    response.delete_cookie(cookie_name(settings), path="/", httponly=True, samesite="strict",
                           secure=settings.public_base_url.startswith("https://"))
    return {"ok": True}


@router.get("/me", response_model=AccountResponse)
async def me(request: Request):
    user_id = session_user_id(request)
    if user_id is None:
        raise problem(401, "Not signed in.", "尚未登录。")
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        if user is None:
            raise problem(401, "Not signed in.", "尚未登录。")
        return {"user": view(user)}

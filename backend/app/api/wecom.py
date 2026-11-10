"""The bank app's side of the real WeCom assistant (the bot itself: app/channels/wecom.py).

The customer asks the app for a one-time link code, which takes the transaction PIN, and sends it to the bot in WeCom
("绑定 123456"); the bot then answers that WeCom account about this bank account until either side unlinks it.
"""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.agent import locks, verify
from app.agent.verify import VerifyError
from app.api.security import problem, require_user
from app.channels import wecom
from app.models import UserAccount

router = APIRouter(prefix="/api/wecom", dependencies=[Depends(require_user)])


class CodeIn(BaseModel):
    pin: str = Field(pattern=r"^\d{6}$")


def view(request: Request, session: Session, user_id: str) -> dict:
    bot = request.app.state.runtime.wecom
    link = next(iter(wecom.links(session, user_id=user_id)), None)
    out = {"bot": bot.status, "linked": link is not None}
    if link is not None:
        out |= {"userid": wecom.masked(link.openid), "linked_at": link.created_at}
    return out


@router.get("/link")
async def link_status(request: Request, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        return view(request, session, user_id)


@router.post("/code")
async def link_code(request: Request, body: CodeIn, user_id: str = Depends(require_user)):
    """A code that links a WeCom account to this bank account, valid ten minutes. Like linking the simulated WeChat it
    takes the PIN (a wrong one counts towards the safety lock), and nothing is linked while that lock is on."""
    runtime = request.app.state.runtime
    if not runtime.wecom.configured:
        raise problem(409, "The WeCom assistant isn't switched on for this bank.", "本行还没有开通企业微信助手。", "WECOM_OFF")
    with Session(runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        if any(lock.scope in ("red", "agent") for lock in locks.active(session, user_id)):
            raise problem(423, "The safety lock is on: nothing can be linked until it's lifted.",
                          "安全锁已开启，解除前不能绑定。", "LOCKED")
        try:
            verify.check_pin(session, user, body.pin, None)
        except VerifyError as exc:
            raise problem(exc.status, exc.en, exc.zh, exc.code) from None
        code, expires = wecom.new_code(session, user_id)
        session.commit()
        return {"code": code, "expires_at": expires}


@router.post("/unlink")
async def unlink(request: Request, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        wecom.revoke(session, wecom.links(session, user_id=user_id))
        session.commit()
        return view(request, session, user_id)

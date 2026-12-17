"""Sign-in, sign-out and the current user."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import authentik_mail, stack_mail, userstatus
from ..auth import load_providers, provider_enabled
from ..auth import breakglass
from ..config import get_settings
from ..db import get_db
from ..models import AuditLog, User, utcnow
from ..security import Principal, adopt_subject, audit, client_ip, current_principal, start_session

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/providers")
def providers(db: Session = Depends(get_db)):
    """Sign-in options for the login page (break-glass is never listed)."""
    out = []
    for name, p in load_providers().items():
        if p.kind == "token" or not provider_enabled(db, name):
            continue
        out.append({"name": name, "kind": p.kind, "display_name": p.display_name})
    return out


@router.get("/{provider}/login")
async def login(provider: str, request: Request, silent: bool = False, db: Session = Depends(get_db)):
    """silent=true: Reload rights. A prompt=none round trip to the provider
    refreshes the user's groups (and so roles) without signing out."""
    p = load_providers().get(provider)
    if p is None or p.kind != "redirect" or not provider_enabled(db, provider):
        raise HTTPException(status_code=404, detail="Unknown sign-in provider")
    if silent:
        request.session["reload"] = True
        return await p.begin_login(request, silent=True)
    return await p.begin_login(request)


@router.get("/{provider}/callback")
async def callback(provider: str, request: Request, db: Session = Depends(get_db)):
    p = load_providers().get(provider)
    if p is None or p.kind != "redirect" or not provider_enabled(db, provider):
        raise HTTPException(status_code=404, detail="Unknown sign-in provider")
    reload = bool(request.session.pop("reload", False))
    if request.query_params.get("error") in ("login_required", "consent_required", "interaction_required"):
        # A silent reload the provider couldn't answer without the user.
        return RedirectResponse(url="/?reload=signin-needed", status_code=303)
    ident = await p.complete_login(request)
    user = db.scalar(select(User).where(User.provider == provider, User.subject == ident.subject))
    if user is None:
        user = User(provider=provider, subject=ident.subject, username=ident.username)
        db.add(user)
    user.username = ident.username
    before = user.email
    if not user.email_locked:                       # an address an admin set stays (Planning_User-Email U1)
        user.email = ident.email or user.email or stack_mail.default_address(db, ident.username)
    user.display_name = ident.display_name
    user.groups = ident.groups
    user.last_login = utcnow()
    userstatus.enable_after_sign_in(db, user)
    db.commit()
    adopt_subject(db, user)
    if user.email and user.email != before and not ident.email:
        authentik_mail.sync(db, user)               # a default address goes to Authentik too (question 245); best effort
    if user.disabled_at is not None:
        raise HTTPException(status_code=403, detail="This account is disabled in LABaPe. Ask an administrator.")
    start_session(request, user)
    audit(db, user.username, "auth.reload_rights" if reload else "auth.login",
          detail={"provider": provider, "groups": ident.groups}, source_ip=client_ip(request))
    return RedirectResponse(url="/?reload=done" if reload else "/", status_code=303)


class BreakglassIn(BaseModel):
    token: str


@router.post("/breakglass")
def breakglass_login(body: BreakglassIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    local = request.headers.get("x-labape-local") == "1"
    user, reason = breakglass.redeem(db, body.token.strip(), local)
    if user is None:
        audit(db, "breakglass", "auth.breakglass", outcome="denied", detail={"reason": reason}, source_ip=ip)
        raise HTTPException(status_code=401, detail=f"Break-glass sign-in refused: {reason}")
    start_session(request, user, breakglass=True, minutes=get_settings().breakglass_session_minutes,
                  grant=breakglass.grant_id(db, body.token.strip()))
    audit(db, "breakglass", "auth.breakglass", source_ip=ip)
    return {"ok": True}


@router.get("/me")
def me(request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    user = db.get(User, p.user_id)
    exp = request.session.get("exp")
    # The sign-in before this one (this session's own is the latest).
    logins = list(db.scalars(select(AuditLog.at).where(AuditLog.actor == p.username, AuditLog.action == "auth.login")
                             .order_by(AuditLog.id.desc()).limit(2)))
    return {
        "username": p.username,
        "display_name": p.display_name,
        "email": user.email if user else "",
        "provider": user.provider if user else "",
        "groups": p.groups,
        "roles": sorted(p.roles),
        "breakglass": p.breakglass,
        "last_login": user.last_login if user else None,
        "previous_login": logins[1] if len(logins) > 1 else None,
        "member_since": user.created_at if user else None,
        "session_expires": dt.datetime.fromtimestamp(exp, dt.timezone.utc) if exp else None,
    }


DEFAULT_PAGE_SIZE = 50


class PreferencesIn(BaseModel):
    page_size: int = Field(ge=5, le=1000)


def _prefs(user: User | None) -> dict:
    return {"page_size": DEFAULT_PAGE_SIZE, **((user.preferences if user else None) or {})}


@router.get("/me/preferences")
def my_preferences(db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The signed-in user's own settings (L1): the rows per page of every paged list (50 by default)."""
    return _prefs(db.get(User, p.user_id))


@router.put("/me/preferences")
def set_my_preferences(body: PreferencesIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    user = db.get(User, p.user_id)
    if user is None:
        raise HTTPException(409, "Break-glass sessions have no profile to keep preferences in")
    user.preferences = {**(user.preferences or {}), "page_size": body.page_size}
    db.commit()
    return _prefs(user)


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("uid")
    request.session.clear()
    if uid:
        user = db.get(User, uid)
        audit(db, user.username if user else str(uid), "auth.logout", source_ip=client_ip(request))
    return {"ok": True}

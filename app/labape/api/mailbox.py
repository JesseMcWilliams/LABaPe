"""Admin -> Mail -> Mailboxes: the stack's mailbox server, Stalwart (Planning_Mail-Server, design §95)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import mailbox
from ..db import get_db
from ..errors import FieldError
from ..models import User
from ..security import Principal, audit, client_ip, current_principal, require_roles

router = APIRouter(tags=["mailbox"])


class EnableIn(BaseModel):
    hostname: str = Field(default="", max_length=253)
    bind: str = Field(default="", max_length=15)


class HostnameIn(BaseModel):
    hostname: str = Field(min_length=1, max_length=253)


class CatchAllIn(BaseModel):
    catch_all: bool


class AppPasswordIn(BaseModel):
    description: str = Field(default="mail client", max_length=80)


def _need() -> None:
    if not mailbox.available():
        raise FieldError("mailbox", "This install has no mailbox server (its compose file doesn't define one).", status_code=409)


def _fail(exc: Exception, field: str = "mailbox", code: int = 409) -> FieldError:
    return FieldError(field, str(exc), status_code=code)


@router.get("/api/admin/mailbox")
def overview(db: Session = Depends(get_db), _: Principal = Depends(require_roles("admin"))):
    return mailbox.status(db)


@router.post("/api/admin/mailbox/enable")
def enable(body: EnableIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    _need()
    try:
        req = mailbox.enable(db, p.username, body.hostname, body.bind)
    except mailbox.MailboxError as exc:
        raise _fail(exc, "hostname", 422 if "name" in str(exc) or "domain" in str(exc) or "address" in str(exc) else 409) from exc
    audit(db, p.username, "mailbox.enable", detail={"request": req["id"]}, source_ip=client_ip(request))
    return {**mailbox.status(db), "queued": True}


@router.post("/api/admin/mailbox/disable")
def disable(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    _need()
    try:
        req = mailbox.disable(db, p.username)
    except mailbox.MailboxError as exc:
        raise _fail(exc) from exc
    audit(db, p.username, "mailbox.disable", detail={"request": req["id"]}, source_ip=client_ip(request))
    return {**mailbox.status(db), "queued": True}


@router.post("/api/admin/mailbox/sync")
def sync_now(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    _need()
    if not mailbox.config(db)["enabled"]:
        raise FieldError("mailbox", "The mail server is off.", status_code=409)
    out = mailbox.sync(db)
    audit(db, p.username, "mailbox.sync", detail={k: v for k, v in out.items() if k != "ok"}, source_ip=client_ip(request))
    return {**mailbox.status(db), "result": out}


class OwnMailIn(BaseModel):
    own_mail: bool


@router.put("/api/admin/mailbox/own-mail")
def put_own_mail(body: OwnMailIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """Send LABaPe's own mail (alerts, job and lease emails) through this server (question 257)."""
    c = mailbox.config(db)
    if body.own_mail and not (c["enabled"] and c["bootstrapped"]):
        raise FieldError("own_mail", "Set up the mail server first.", status_code=409)
    mailbox.save(db, {**c, "own_mail": body.own_mail})
    audit(db, p.username, "mailbox.own_mail", detail={"on": body.own_mail}, source_ip=client_ip(request))
    return mailbox.status(db)


@router.put("/api/admin/mailbox/hostname")
def put_hostname(body: HostnameIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """The name mail clients use for the server, changed after set-up; its certificate follows at the next pass."""
    _need()
    try:
        name = mailbox.set_hostname(db, body.hostname, p.username)
    except mailbox.MailboxError as exc:
        raise _fail(exc, "hostname", 422 if "host name" in str(exc) else 409) from exc
    audit(db, p.username, "mailbox.hostname", detail={"hostname": name}, source_ip=client_ip(request))
    return mailbox.status(db)


@router.put("/api/admin/mailbox/catch-all")
def put_catch_all(body: CatchAllIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    c = mailbox.config(db)
    mailbox.save(db, {**c, "catch_all": body.catch_all})
    audit(db, p.username, "mailbox.catch_all", detail={"on": body.catch_all}, source_ip=client_ip(request))
    return mailbox.status(db)


def _app_password(db: Session, user: User | None, body: AppPasswordIn, request: Request, actor: Principal) -> dict:
    _need()
    if user is None:
        raise FieldError("user", "No such user.", status_code=404)
    try:
        out = mailbox.create_app_password(db, user, body.description)
    except mailbox.MailboxError as exc:
        raise _fail(exc) from exc
    audit(db, actor.username, "mailbox.app_password", object_type="user", object_id=user.id,
          detail={"for": user.username, "description": body.description}, source_ip=client_ip(request))
    return out


@router.post("/api/mailbox/app-password")
def my_app_password(body: AppPasswordIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The signed-in user's own app password for their mailbox; the secret is shown once."""
    return _app_password(db, db.get(User, p.user_id), body, request, p)


def _app_password_list(db: Session, user: User | None) -> dict:
    _need()
    if user is None:
        raise FieldError("user", "No such user.", status_code=404)
    try:
        return mailbox.list_app_passwords(db, user)
    except mailbox.MailboxError as exc:
        raise _fail(exc) from exc


def _app_password_revoke(db: Session, user: User | None, pid: str, request: Request, actor: Principal) -> dict:
    _need()
    if user is None:
        raise FieldError("user", "No such user.", status_code=404)
    try:
        desc = mailbox.revoke_app_password(db, user, pid)
    except mailbox.MailboxError as exc:
        raise _fail(exc, code=404 if "no such" in str(exc) else 409) from exc
    audit(db, actor.username, "mailbox.app_password.revoke", object_type="user", object_id=user.id,
          detail={"for": user.username, "description": desc}, source_ip=client_ip(request))
    return mailbox.list_app_passwords(db, user)


@router.get("/api/mailbox/app-passwords")
def my_app_passwords(db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The signed-in user's own app passwords: descriptions only, never a secret."""
    return _app_password_list(db, db.get(User, p.user_id))


@router.delete("/api/mailbox/app-passwords/{pid}")
def revoke_my_app_password(pid: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    return _app_password_revoke(db, db.get(User, p.user_id), pid, request, p)


@router.get("/api/admin/mailbox/users/{user_id}/app-passwords")
def user_app_passwords(user_id: int, db: Session = Depends(get_db), _: Principal = Depends(require_roles("admin"))):
    return _app_password_list(db, db.get(User, user_id))


@router.delete("/api/admin/mailbox/users/{user_id}/app-passwords/{pid}")
def revoke_user_app_password(user_id: int, pid: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    return _app_password_revoke(db, db.get(User, user_id), pid, request, p)


@router.post("/api/admin/mailbox/users/{user_id}/app-password")
def user_app_password(user_id: int, body: AppPasswordIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    return _app_password(db, db.get(User, user_id), body, request, p)


@router.get("/api/mailbox/info")
def info(db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """What a mail client needs (the page for everyone who signs in): server name and ports, when the server is on,
    and the signed-in user's own mailbox address (empty when their address isn't in the internal domain)."""
    c = mailbox.config(db)
    if not (c["enabled"] and c["bootstrapped"]):
        return {"enabled": False}
    user = db.get(User, p.user_id)
    mine = next((f"{name}@{mailbox.domain(db)}" for name, u in mailbox.wanted(db).items() if user and u and u.id == user.id), "")
    return {"enabled": True, "host": c["hostname"], "imaps": 993, "submissions": 465, "domain": mailbox.domain(db), "address": mine}

"""Admin -> Forgejo (design §86): status, the break-glass administrator's password, and the host-side jobs."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import forgejo
from ..db import get_db
from ..errors import FieldError
from ..security import Principal, audit, client_ip, require_roles

router = APIRouter(prefix="/api/admin/forgejo", tags=["forgejo"])


@router.get("")
def forgejo_status(db: Session = Depends(get_db), _: Principal = Depends(require_roles("admin"))):
    return forgejo.status(db)


@router.post("/break-glass/reveal")
def reveal(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """The break-glass administrator's password, shown to an admin who asks (audited; every reveal is a row)."""
    value = forgejo.get(db, "admin_password")
    audit(db, p.username, "forgejo.breakglass.reveal", object_type="forgejo", object_id=forgejo.ADMIN_USER,
          outcome="ok" if value else "missing", source_ip=client_ip(request))
    if not value:
        raise FieldError("password", "The platform store holds no break-glass password: reset it.", status_code=404)
    return {"username": forgejo.ADMIN_USER, "password": value}


def _queue(op: str, audit_action: str, request: Request, db: Session, p: Principal, **extra) -> dict:
    try:
        req = forgejo.queue(op, p.username, **extra)
    except forgejo.ForgejoError as exc:
        raise FieldError("agent", str(exc), status_code=409) from exc
    audit(db, p.username, audit_action, object_type="forgejo", object_id=op, detail={"request": req["id"]},
          source_ip=client_ip(request))
    return {"queued": True, "request": req["id"]}


class DeployIn(BaseModel):
    hostname: str


@router.post("/deploy")
def deploy(body: DeployIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """Set Forgejo up on a stack that has none (the update agent runs `ctl.sh ensure <name>`: the name joins the web
    certificate, the containers start, the break-glass account and the sign-in are made)."""
    if forgejo.hostname():
        raise FieldError("hostname", "Forgejo is already set up on this stack.", status_code=409)
    try:
        name = forgejo.check_name(body.hostname)
    except forgejo.ForgejoError as exc:
        raise FieldError("hostname", str(exc), status_code=422) from exc
    return _queue("ensure", "forgejo.deploy", request, db, p, name=name)


@router.post("/break-glass/reset")
def reset(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """A new break-glass password (the update agent sets it in Forgejo and the platform store)."""
    return _queue("reset-admin", "forgejo.breakglass.reset", request, db, p)


@router.post("/oidc/apply")
def apply_oidc(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """Configure (or repair) Forgejo's sign-in through the stack's provider."""
    return _queue("oidc", "forgejo.oidc.apply", request, db, p)


@router.post("/mirror")
def mirror_repo(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """A private pull mirror of LABaPe's own repository in Forgejo (or a fetch now, when it exists)."""
    return _queue("mirror", "forgejo.mirror", request, db, p)


@router.post("/envrepo")
def envrepo_setup(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """Make the repository for environment definitions and the API's token for it (design §90)."""
    return _queue("envrepo", "forgejo.envrepo", request, db, p)


@router.post("/runner")
def runner_setup(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """A Forgejo Actions runner for the stack (design §91): registered, started, jobs run inside its container."""
    return _queue("runner", "forgejo.runner", request, db, p)

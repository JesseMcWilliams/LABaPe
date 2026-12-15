"""Admin -> DNS (design §92): the names the stack answers, the stack's address, upstream servers, manual records."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import internaldns as dns
from .. import update
from ..db import get_db
from ..errors import FieldError
from ..security import Principal, audit, client_ip, require_roles

router = APIRouter(prefix="/api/admin/dns", tags=["dns"])


class SettingsIn(BaseModel):
    address: str = Field(default="", max_length=45)
    upstream: list[str] = Field(default_factory=list, max_length=4)
    forward_ad: bool = True


class ManualIn(BaseModel):
    name: str = Field(max_length=253)
    address: str = Field(max_length=45)
    note: str = Field(default="", max_length=200)


def _view(db: Session) -> dict:
    c = dns.config(db)
    agent = update.agent_installed()
    return {"enabled": c["enabled"], "address": c["address"], "upstream": c["upstream"], "manual": c["manual"],
            "forward_ad": c["forward_ad"], "ad_zones": dns.ad_zones(db) if c["forward_ad"] else [], "records": dns.records(db), "domain": dns.domain(), "state": dns.state(), "agent": agent,
            "busy": update.busy() if agent else False}


def _bad(exc: Exception, field: str = "address", code: int = 422) -> FieldError:
    return FieldError(field, str(exc), status_code=code)


@router.get("")
def overview(db: Session = Depends(get_db), _: Principal = Depends(require_roles("admin"))):
    return _view(db)


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    try:
        addr, ups = dns.check_settings(body.address, body.upstream)
    except dns.DnsError as exc:
        raise _bad(exc) from exc
    c = dns.config(db)
    dns.save(db, {**c, "address": addr, "upstream": ups, "forward_ad": body.forward_ad})
    dns.sync(db, fresh=True)
    audit(db, p.username, "dns.settings", object_type="dns", object_id="settings", detail={"address": addr, "upstream": ups},
          source_ip=client_ip(request))
    return _view(db)


@router.put("/manual")
def put_manual(body: ManualIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    c = dns.config(db)
    items = [m for m in c["manual"] if m["name"] != body.name.strip().lower().rstrip(".")] + [body.model_dump()]
    try:
        items = dns.check_manual(items)
    except dns.DnsError as exc:
        raise _bad(exc, "name") from exc
    dns.save(db, {**c, "manual": items})
    dns.sync(db)
    audit(db, p.username, "dns.manual.put", object_type="dns", object_id=body.name, source_ip=client_ip(request))
    return _view(db)


@router.delete("/manual/{name}")
def delete_manual(name: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    c = dns.config(db)
    dns.save(db, {**c, "manual": [m for m in c["manual"] if m["name"] != name.lower()]})
    dns.sync(db)
    audit(db, p.username, "dns.manual.delete", object_type="dns", object_id=name, source_ip=client_ip(request))
    return _view(db)


def _switch(op: str, request: Request, db: Session, p: Principal) -> dict:
    c = dns.config(db)
    if op == "enable" and not c["address"]:
        raise FieldError("address", "Set the stack's address first: the address the resolver listens on and answers with.", status_code=422)
    try:
        req = dns.queue(op, p.username, c["address"])
    except dns.DnsError as exc:
        raise FieldError("agent", str(exc), status_code=409) from exc
    dns.save(db, {**c, "enabled": op == "enable"})
    if op == "enable":
        dns.sync(db)
    audit(db, p.username, f"dns.{op}", object_type="dns", object_id=c["address"], detail={"request": req["id"]},
          source_ip=client_ip(request))
    return {**_view(db), "queued": True}


@router.post("/enable")
def enable(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    return _switch("enable", request, db, p)


@router.post("/disable")
def disable(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    return _switch("disable", request, db, p)

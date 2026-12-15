"""Admin -> Web proxy (design §88): what Caddy serves, and the extra sites an admin adds."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import update, webproxy
from ..db import get_db
from ..errors import FieldError
from ..security import Principal, audit, client_ip, require_roles

router = APIRouter(prefix="/api/admin/webproxy", tags=["webproxy"])


class EntryIn(BaseModel):
    name: str = Field(max_length=253)
    upstream: str = Field(max_length=300)
    auth: str = "none"
    insecure: bool = False
    note: str = Field(default="", max_length=200)


@router.get("")
def overview(db: Session = Depends(get_db), _: Principal = Depends(require_roles("admin"))):
    agent = update.agent_installed()
    return {"entries": webproxy.entries(db), "state": webproxy.state(), "reserved": sorted(webproxy.reserved()),
            "agent": agent, "busy": update.busy() if agent else False}


def _apply(items: list[dict], request: Request, db: Session, p: Principal, action: str, name: str) -> dict:
    try:
        req = webproxy.queue("apply", p.username, items)
    except webproxy.ProxyError as exc:
        raise FieldError("agent", str(exc), status_code=409) from exc
    webproxy.save(db, items)
    audit(db, p.username, action, object_type="webproxy", object_id=name, detail={"request": req["id"], "sites": len(items)},
          source_ip=client_ip(request))
    return {"queued": True, "request": req["id"], "entries": items}


@router.put("/entries")
def put_entry(body: EntryIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """Add a site, or change the one with that name."""
    try:
        e = webproxy.normalise(body.model_dump())
    except webproxy.ProxyError as exc:
        raise FieldError("name" if "host name" in str(exc) or "own names" in str(exc) else "upstream", str(exc)) from exc
    items = [x for x in webproxy.entries(db) if x["name"] != e["name"]] + [e]
    if len(items) > webproxy.MAX_ENTRIES:
        raise FieldError("name", f"At most {webproxy.MAX_ENTRIES} extra sites.")
    return _apply(sorted(items, key=lambda x: x["name"]), request, db, p, "webproxy.put", e["name"])


@router.delete("/entries/{name}")
def delete_entry(name: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    items = webproxy.entries(db)
    if name.lower() not in {x["name"] for x in items}:
        raise FieldError("name", f"{name} isn't one of the extra sites (the stack's own sites can't be removed here).", status_code=404)
    return _apply([x for x in items if x["name"] != name.lower()], request, db, p, "webproxy.delete", name.lower())


@router.post("/refresh")
def refresh(request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """Ask the host to read what Caddy serves and the certificate again."""
    try:
        req = webproxy.queue("refresh", p.username)
    except webproxy.ProxyError as exc:
        raise FieldError("agent", str(exc), status_code=409) from exc
    return {"queued": True, "request": req["id"]}

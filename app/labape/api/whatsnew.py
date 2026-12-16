"""Admin -> What's new (plan Planning_Upgrade-Catch-Up.md)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import whatsnew
from ..db import get_db
from ..security import Principal, audit, require_roles

router = APIRouter(prefix="/api/admin/whatsnew", tags=["whatsnew"])


@router.get("")
def overview(db: Session = Depends(get_db), _: Principal = Depends(require_roles("admin"))):
    return whatsnew.overview(db)


@router.post("/seen")
def seen(db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    """The admin has read the release notes: the dashboard stops pointing at them (notes stay until dismissed)."""
    whatsnew.mark_seen(db)
    audit(db, p.username, "whatsnew.seen", object_type="whatsnew")
    return whatsnew.overview(db)


@router.post("/notes/{note_id}/dismiss")
def dismiss(note_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_roles("admin"))):
    whatsnew.dismiss(db, note_id)
    audit(db, p.username, "whatsnew.dismiss", object_type="whatsnew", object_id=note_id)
    return whatsnew.overview(db)

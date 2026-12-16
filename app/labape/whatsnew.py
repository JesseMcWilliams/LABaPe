"""What's new after an update (plan Planning_Upgrade-Catch-Up.md): the changelog sections since the release an admin
last looked at, and the upgrade notes the release's catch-up (container/post-update.sh) wrote to `update/whatsnew.json`:
what the update did or skipped, and what an admin may want to do. Notes are dismissed one by one; "seen" is the release
the admin last acknowledged. Both are stack-wide, kept in the setting `whatsnew`."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from sqlalchemy.orm import Session

from . import update, version
from .config import get_settings
from .models import Setting

KEY = "whatsnew"
SECTION = re.compile(r"^## \[(\d+\.\d+\.\d+[^\]]*)\](?: - (\S+))?\s*$", re.M)


def _state(db: Session) -> dict:
    row = db.get(Setting, KEY)
    return dict(row.value) if row else {}


def _save(db: Session, state: dict) -> None:
    row = db.get(Setting, KEY)
    if row is None:
        db.add(Setting(key=KEY, value=state))
    else:
        row.value = state
    db.commit()


def changelog_path() -> Path:
    d = get_settings().help_dir
    return (d if d.is_dir() else Path(__file__).resolve().parents[2]) / "CHANGELOG.md"


def releases(since: str, upto: str) -> list[dict]:
    """The CHANGELOG sections newer than `since` and no newer than `upto` (versions like v0.8.5), newest first."""
    try:
        text = changelog_path().read_text(encoding="utf-8")
    except OSError:
        return []
    marks = list(SECTION.finditer(text))
    lo, hi = version.parse(since), version.parse(upto)
    out = []
    for i, m in enumerate(marks):
        v = version.parse(m.group(1))
        if v is None or (hi and v > hi) or (lo and v <= lo):
            continue
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end]
        body = re.split(r"^## \[", body, maxsplit=1, flags=re.M)[0].strip()
        out.append({"version": f"v{m.group(1)}", "date": m.group(2) or "", "markdown": body})
    return out


def notes(db: Session) -> list[dict]:
    try:
        raw = json.loads((update.folder() / "whatsnew.json").read_text(encoding="utf-8")).get("notes", [])
    except (OSError, ValueError):
        raw = []
    gone = set(_state(db).get("dismissed", []))
    from . import forgejo
    if forgejo.hostname():
        gone.add("forgejo-offer")                      # its cause is gone
    return [n for n in reversed(raw) if n.get("id") not in gone]


def agent_state() -> dict:
    """Whether the installed update agent is the release's own: its hash (kept in agent.json by the catch-up) against the
    copy in this image. `None` is an agent too old to record it."""
    info = update._read("agent.json") or {}
    mine = get_settings().engine_dir / "deploy" / "update-agent" / "labape-update.sh"
    try:
        want = hashlib.sha256(mine.read_bytes()).hexdigest()
    except OSError:
        return {"known": False, "current": None}
    have = info.get("sha256")
    return {"known": bool(info), "current": (have == want) if have else None}


def overview(db: Session) -> dict:
    st = _state(db)
    cur = version.current()
    seen = st.get("seen", "")
    shown = releases(seen or "v0.0.0", cur) if seen else releases("v0.0.0", cur)[:1]
    ns = notes(db)
    ag = agent_state()
    agent_old = bool(update.agent_installed() and ag["current"] is not True and ag["known"])
    return {"version": cur, "seen": seen, "releases": shown, "notes": ns, "agent": {**ag, "out_of_date": agent_old},
            "unseen": len(shown) + len(ns) + (1 if agent_old else 0)}


def mark_seen(db: Session) -> None:
    st = _state(db)
    st["seen"] = version.current()
    _save(db, st)


def dismiss(db: Session, note_id: str) -> None:
    st = _state(db)
    st["dismissed"] = sorted({*st.get("dismissed", []), note_id})[-200:]
    _save(db, st)

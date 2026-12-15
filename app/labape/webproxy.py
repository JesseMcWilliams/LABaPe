"""Admin -> Web proxy (design §88): the extra sites Caddy serves, kept as a list in the settings and applied by the host.

The list is the truth; the update agent turns it into one Caddy snippet per site (container/caddy/proxy_sites.py, which
checks every field again with the same rules before it writes anything) and checks the result with `caddy validate`
before Caddy reloads. What Caddy really serves comes back in `update/webproxy.json`.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from . import update
from .config import get_settings
from .models import Setting

KEY = "webproxy.entries"
NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")
UPSTREAM_RE = re.compile(r"^(?:(https?)://)?([A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?):([0-9]{1,5})$")
MAX_ENTRIES = 50
AUTHS = ("none", "admin")


class ProxyError(ValueError):
    pass


def reserved() -> set[str]:
    """The stack's own names: a site may not take one over."""
    s = get_settings()
    names = {(urlsplit(s.public_url).hostname or "").lower(), s.forgejo_hostname.strip().lower(), "localhost"}
    names |= {n.strip().lower() for n in s.alt_names.split(",") if n.strip()}
    return {n for n in names if n}


def normalise(e: dict, taken: set[str] | None = None) -> dict:
    """One entry in its stored form; ProxyError with the reason when it isn't acceptable."""
    name = str(e.get("name", "")).strip().lower()
    if not NAME_RE.match(name) or re.fullmatch(r"[0-9.]+", name):
        raise ProxyError(f"{name!r} isn't a host name (letters, digits and hyphens, dots between labels; not an address)")
    if name in (reserved() if taken is None else taken):
        raise ProxyError(f"{name} is one of the stack's own names")
    m = UPSTREAM_RE.match(str(e.get("upstream", "")).strip())
    if not m or not 1 <= int(m.group(4)) <= 65535:
        raise ProxyError("the upstream is host:port, optionally http:// or https:// in front (for example http://wiki.lab:8080)")
    scheme = m.group(1) or "http"
    auth = str(e.get("auth", "none"))
    if auth not in AUTHS:
        raise ProxyError(f"auth is one of {', '.join(AUTHS)}")
    insecure = bool(e.get("insecure", False))
    if insecure and scheme != "https":
        raise ProxyError("'don't verify the upstream's certificate' only applies to an https upstream")
    return {"name": name, "upstream": f"{scheme}://{m.group(2)}:{int(m.group(4))}", "auth": auth, "insecure": insecure,
            "note": str(e.get("note", ""))[:200]}


def entries(db: Session) -> list[dict]:
    row = db.get(Setting, KEY)
    return list((row.value or {}).get("entries", [])) if row else []


def save(db: Session, items: list[dict]) -> None:
    row = db.get(Setting, KEY)
    if row is None:
        db.add(Setting(key=KEY, value={"entries": items}))
    else:
        row.value = {"entries": items}
    db.commit()


def state() -> dict | None:
    """What the host last wrote: the sites Caddy serves, the certificate, whether the last apply worked."""
    try:
        return json.loads((update.folder() / "webproxy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def queue(op: str, actor: str, items: list[dict] | None = None) -> dict:
    if not update.agent_installed():
        raise ProxyError("the update agent isn't installed on this host: run `python3 container/caddy/proxy_sites.py refresh` there")
    if update.busy():
        raise ProxyError("the update agent is busy with something else; try again when it has finished")
    extra = {"entries": items} if op == "apply" else {}
    return update.write_request("webproxy", op, actor, **extra)

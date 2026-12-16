"""Forgejo in the stack (design §85, §86): its two secrets in the platform store and the update agent's requests.

Forgejo itself is a compose service. What it needs from LABaPe is small: the OIDC client secret it signs people in
with and the break-glass administrator's password, both kept in the platform store (OpenBao by default) under
`settings/forgejo_*`; and two jobs only the host can do (the agent runs `container/forgejo/ctl.sh`): configure
sign-in through the stack's provider, and reset the break-glass password.
"""
from __future__ import annotations

import re
import secrets as _secrets
import string
from urllib.parse import urlsplit

import httpx

from sqlalchemy.orm import Session

from . import update
from .config import get_settings
from .security import get_secret, put_secret

SECRETS = {"oidc_secret": "settings/forgejo_oidc_secret", "admin_password": "settings/forgejo_admin_password",
           "api_token": "settings/forgejo_api_token"}
ADMIN_USER = "labape-breakglass"
OPS = ("oidc", "reset-admin", "mirror", "envrepo", "runner", "ensure")                       # what the agent's `forgejo` action does (ctl.sh)
ADMIN_GROUP = "forgejo-admins"
USER_GROUP = "forgejo-users"


class ForgejoError(RuntimeError):
    pass


def _path(name: str) -> str:
    if name not in SECRETS:
        raise ForgejoError(f"unknown Forgejo secret {name!r} (one of {', '.join(SECRETS)})")
    return SECRETS[name]


def get(db: Session, name: str) -> str | None:
    return get_secret(db, _path(name))


def put(db: Session, name: str, value: str) -> None:
    put_secret(db, _path(name), value)


def get_or_create(db: Session, name: str) -> str:
    """The stored value, or a new random one stored first (the OIDC client secret is made once)."""
    value = get(db, name)
    if value:
        return value
    value = "".join(_secrets.choice(string.ascii_letters + string.digits) for _ in range(48))
    put(db, name, value)
    return value


def get_settings_ssh_port() -> int:
    return get_settings().forgejo_ssh_port


def hostname() -> str:
    return get_settings().forgejo_hostname.strip().lower()


HEALTH_URL = "http://labape-forgejo:3000/api/healthz"       # on the stack's own network


def probe(timeout: float = 3.0) -> tuple[bool, str]:
    """(answers, what it said): Forgejo's own health endpoint, which also pings its database."""
    try:
        r = httpx.get(HEALTH_URL, timeout=timeout)
        if r.status_code == 200 and r.json().get("status") == "pass":
            return True, "answers; its database answers"
        return False, f"health check answered HTTP {r.status_code}"
    except (httpx.HTTPError, ValueError) as exc:
        return False, f"doesn't answer ({exc.__class__.__name__})"


def check(db: Session) -> dict | None:
    """The dashboard's row for Forgejo, or None when this stack has none."""
    host = hostname()
    if not host:
        return None
    ok, said = probe()
    return {"name": "forgejo", "display_name": "Forgejo (git hosting)", "status": "ok" if ok else "error",
            "message": f"https://{host}/ {said}", "url": f"https://{host}/"}


def mirror_status(db: Session) -> dict | None:
    """The mirror of LABaPe's own repository and where its documents are (design §91); None before the API token exists.

    The mirror carries `User_Docs/` (the guides) and `Claude_Docs/` (design and planning), so the documents are
    browsable, searchable and versioned in Forgejo without a second copy to keep in step.
    """
    host = hostname()
    token = get(db, "api_token") if host else None
    if not token:
        return None
    base = f"https://{host}/labape/LABaPe"
    out = {"url": base, "exists": False, "updated": None, "user_docs_url": f"{base}/src/branch/main/User_Docs",
           "design_docs_url": f"{base}/src/branch/main/Claude_Docs"}
    try:
        r = httpx.get("http://labape-forgejo:3000/api/v1/repos/labape/LABaPe", headers={"Authorization": f"token {token}"}, timeout=5.0)
        if r.status_code == 200:
            out.update(exists=True, updated=r.json().get("mirror_updated") or r.json().get("updated_at"))
    except (httpx.HTTPError, ValueError):
        pass
    return out


def status(db: Session) -> dict:
    """What the Admin page shows: where Forgejo is, and which of its secrets the platform store holds."""
    host = hostname()
    ssh_port = get_settings().forgejo_ssh_port
    return {"installed": bool(host), "suggested_name": suggested_name(), "hostname": host, "url": f"https://{host}/" if host else "",
            "ssh_port": ssh_port, "clone_ssh": f"ssh://git@{host}:{ssh_port}/" if host else "",
            "admin_user": ADMIN_USER, "admin_groups": [ADMIN_GROUP, USER_GROUP],
            "oidc_secret_stored": bool(get(db, "oidc_secret")), "admin_password_stored": bool(get(db, "admin_password")),
            "health": dict(zip(("ok", "detail"), probe())) if host else None, "mirror": mirror_status(db), "agent": update.agent_installed(), "busy": update.busy() if update.agent_installed() else False}


NAME_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def suggested_name() -> str:
    """git.<the web name's domain>, as ctl.sh ensure builds it; empty for an address or a single label."""
    web = (urlsplit(get_settings().public_url).hostname or "").lower()
    return "git." + web.split(".", 1)[1] if "." in web and not web.replace(".", "").isdigit() else ""


def check_name(name: str) -> str:
    name = name.strip().lower()
    if not NAME_RE.match(name):
        raise ForgejoError("give a full host name such as git.example.lan")
    web = (urlsplit(get_settings().public_url).hostname or "").lower()
    alt = [a.strip().lower() for a in get_settings().alt_names.split(",")] if getattr(get_settings(), "alt_names", "") else []
    if name == web or name in alt:
        raise ForgejoError("that is the stack's own name: Forgejo needs a name of its own")
    return name


def queue(op: str, actor: str, **extra) -> dict:
    """Ask the update agent to run ctl.sh <op> on the host. Raises ForgejoError when it can't."""
    if op not in OPS:
        raise ForgejoError(f"unknown operation {op!r}")
    if not update.agent_installed():
        raise ForgejoError("the update agent isn't installed on this host: run `bash container/forgejo/ctl.sh "
                           f"{op}` in the stack's checkout as the service user")
    if update.busy():
        raise ForgejoError("the update agent is busy with something else; try again when it has finished")
    return update.write_request("forgejo", op, actor, **extra)

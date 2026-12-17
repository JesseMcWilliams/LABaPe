"""Writes a user's address to their Authentik account (Planning_User-Email, question 245), so Forgejo and other apps
that sign in through Authentik get it too.

Authentik's group-search token is read-only on purpose, so this uses the elevated account `authentik-rotator` (Secrets ->
Add elevated account), the one that may reset passwords, to change `email` only. Best effort: it never raises, and says
in words why it didn't.
"""
from __future__ import annotations

import logging

import httpx
from sqlalchemy.orm import Session

from . import appsettings, ca
from .models import User
from .security import get_secret

log = logging.getLogger(__name__)
ELEVATED_SECRET = "elevated/authentik-rotator"


def sync(db: Session, user: User) -> str:
    """Set the user's Authentik email to the one LABaPe holds. Returns "" when done, else why it wasn't."""
    from .api.directory import api_base
    if user.provider == "breakglass" or not user.email:
        return ""
    cfg = appsettings.get(db, "directory")
    base = api_base(cfg)
    token = get_secret(db, ELEVATED_SECRET) or ""
    if not (cfg.enabled and base):
        return "Authentik isn't set up in Settings -> Directory."
    if not token:
        return "no elevated Authentik account (Secrets -> Add elevated account, authentik-rotator)."
    verify = ca.trust() if cfg.verify_tls else False
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    try:
        r = httpx.get(f"{base}/api/v3/core/users/", params={"username": user.username, "page_size": 10},
                      headers=headers, timeout=8, verify=verify)
        r.raise_for_status()
        found = [u for u in r.json().get("results", []) if str(u.get("username", "")).lower() == user.username.lower()]
        if not found:
            return (f"Authentik has no account {user.username}, or the elevated account authentik-rotator can't see it "
                    "(it is usually allowed to manage akadmin only: give it permission to change users, or set the address in Authentik).")
        if str(found[0].get("email", "")).lower() == user.email.lower():
            return ""
        r = httpx.patch(f"{base}/api/v3/core/users/{found[0]['pk']}/", json={"email": user.email},
                        headers=headers, timeout=8, verify=verify)
        r.raise_for_status()
    except httpx.HTTPStatusError as exc:
        return f"Authentik answered HTTP {exc.response.status_code}."
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Authentik address sync for %s failed: %s", user.username, exc)
        return f"Authentik couldn't be reached ({type(exc).__name__})."
    return ""

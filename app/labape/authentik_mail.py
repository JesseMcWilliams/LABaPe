"""Writes a user's address to their Authentik account (Planning_User-Email, question 245), so Forgejo and other apps
that sign in through Authentik get it too.

Authentik's group-search token is read-only on purpose, so this uses its own narrow account, `authentik-mailer`
(question 256). It is made on first use with akadmin's stored password and holds no permissions: each user is granted to
it one by one, only when the user isn't an administrator, so it can't change anyone else's address. Best effort: it never
raises, and says in words why it didn't.
"""
from __future__ import annotations

import logging

import httpx
from sqlalchemy.orm import Session

from . import appsettings, ca, elevated
from .models import User
from .security import get_secret

log = logging.getLogger(__name__)
ELEVATED_SECRET = elevated.PREFIX + elevated.MAILER


def _find(base: str, headers: dict, verify, username: str) -> list[dict]:
    r = httpx.get(f"{base}/api/v3/core/users/", params={"username": username, "page_size": 10},
                  headers=headers, timeout=8, verify=verify)
    if r.status_code == 403:             # an account with no user granted yet may not list users at all
        return []
    r.raise_for_status()
    return [u for u in r.json().get("results", []) if str(u.get("username", "")).lower() == username.lower()]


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
        try:
            elevated.ensure_mailer(db)
        except (elevated.ElevatedError, httpx.HTTPError) as exc:
            return f"no Authentik address account yet: {exc}."
        token = get_secret(db, ELEVATED_SECRET) or ""
    verify = ca.trust() if cfg.verify_tls else False
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    try:
        found = _find(base, headers, verify, user.username)
        if not found:
            why = elevated.grant_user(db, user.username)       # the account sees only the users it was granted
            if why:
                return why
            found = _find(base, headers, verify, user.username)
        if not found:
            return f"Authentik has no account {user.username}, or the address account can't see it."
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

"""Elevated accounts: check that their stored credential still works, and restore an Authentik one with akadmin.

An elevated account (Secrets → Add elevated account) is what rotators use to change secrets that can't change
themselves. For an Authentik token, such as `authentik-rotator` (the token `labape-rotator`), the stored value can
fall out of step with Authentik: the token was recreated, `deploy.sh` ran again, someone rotated it by hand. The
check (`secret_health`, kind `elevated_account`) asks Authentik who the token is; when Authentik refuses it, the
stored akadmin password signs in, sets a new key on the token, and the new key is stored (design §54.1).
"""
from __future__ import annotations

import secrets as _secrets

import httpx
from sqlalchemy.orm import Session

from . import appsettings, authentik_admin as aa, ca
from .security import get_secret, put_secret

PREFIX = "elevated/"
IDENTIFIERS = {"authentik-rotator": "labape-rotator", "authentik-mailer": "labape-mailer"}       # elevated account -> its Authentik token's identifier


class ElevatedError(RuntimeError):
    pass


def token_identifier(account: str) -> str | None:
    """The Authentik token an elevated account is, when it is one LABaPe can restore."""
    if account in IDENTIFIERS:
        return IDENTIFIERS[account]
    return "labape-" + account.removeprefix("authentik-") if account.startswith("authentik-") else None


def _where(db: Session) -> tuple[str, object]:
    from .api.directory import api_base
    cfg = appsettings.get(db, "directory")
    base = api_base(cfg)
    if not base:
        raise ElevatedError("no Authentik URL (Settings > Directory)")
    return base, (ca.trust() if cfg.verify_tls else False)


def works(db: Session, account: str) -> bool | None:
    """True when Authentik accepts the stored credential, False when it refuses it (401/403), None when there is
    nothing stored or Authentik can't be asked."""
    value = get_secret(db, PREFIX + account)
    if not value:
        return None
    base, verify = _where(db)
    r = httpx.get(f"{base}/api/v3/core/users/me/", headers={"Authorization": f"Bearer {value}", "Accept": "application/json"},
                  timeout=15, verify=verify)
    if r.status_code in (401, 403):
        return False
    r.raise_for_status()
    return True


def restore(db: Session, account: str, log=None) -> str:
    """Sign in as akadmin, set a new key on the account's Authentik token, store it, and check it works."""
    ident = token_identifier(account)
    if not ident:
        raise ElevatedError(f"LABaPe can't restore {account}: it isn't an Authentik token it made")
    password = get_secret(db, aa.SECRET)
    if not password:
        raise ElevatedError("akadmin's password isn't stored (Secrets → Authentik administrator), so there's nothing to restore with")
    base, verify = _where(db)
    new = _secrets.token_urlsafe(48)
    try:
        with aa.admin_client(base, password, verify=verify) as c:
            r = c.post(f"{base}/api/v3/core/tokens/{ident}/set_key/", json={"key": new})
    except aa.SignInRefused as exc:
        raise ElevatedError(f"akadmin's stored password doesn't sign in ({exc}): fix that secret first") from exc
    if r.status_code >= 300:
        raise ElevatedError(f"Authentik refused to set a key on token {ident} (HTTP {r.status_code})")
    put_secret(db, PREFIX + account, new)
    if works(db, account) is not True:
        raise ElevatedError(f"the new key for {ident} was stored but Authentik doesn't accept it")
    if log is not None:
        log.write(f"labape: akadmin set a new key on token {ident}; stored as elevated account {account}\n")
    return f"akadmin set a new key on token {ident}"


# --- the address-sync account (question 256) ----------------------------------------------------------------------
MAILER = "authentik-mailer"
MAIL_ROLE = "labape-mail-sync"
MAIL_USER = "labape-mailer"


def _ok(r: httpx.Response, what: str) -> httpx.Response:
    if r.status_code >= 300:
        raise ElevatedError(f"Authentik refused {what} (HTTP {r.status_code})")
    return r


def ensure_mailer(db: Session, log=None) -> str:
    """Make the narrow account that writes users' addresses, once: a role with no permissions of its own, a service
    account holding it and an API token, signed in as akadmin. Each user is granted to the role one by one
    (`grant_user`), so the account can't touch anyone else, administrators included. Stores the token as the
    elevated account `authentik-mailer`. Does nothing when it already works."""
    if works(db, MAILER) is True:
        return ""
    password = get_secret(db, aa.SECRET)
    if not password:
        raise ElevatedError("akadmin's password isn't stored (Secrets -> Authentik administrator), so the address account can't be made")
    base, verify = _where(db)
    key = _secrets.token_urlsafe(48)
    try:
        with aa.admin_client(base, password, verify=verify) as c:
            roles = c.get(f"{base}/api/v3/rbac/roles/", params={"name": MAIL_ROLE}).json().get("results", [])
            role = next((r for r in roles if r["name"] == MAIL_ROLE), None) or _ok(
                c.post(f"{base}/api/v3/rbac/roles/", json={"name": MAIL_ROLE}), "creating the role").json()
            users = c.get(f"{base}/api/v3/core/users/", params={"username": MAIL_USER}).json().get("results", [])
            user = next((u for u in users if u["username"] == MAIL_USER), None)
            if user is None:
                user = _ok(c.post(f"{base}/api/v3/core/users/", json={"username": MAIL_USER, "name": "LABaPe address sync",
                                                                      "type": "service_account", "roles": [role["pk"]]}),
                           "creating the account").json()
            elif role["pk"] not in (user.get("roles") or []):
                _ok(c.patch(f"{base}/api/v3/core/users/{user['pk']}/", json={"roles": [role["pk"], *(user.get("roles") or [])]}),
                    "giving the account its role")
            if c.get(f"{base}/api/v3/core/tokens/{MAIL_USER}/").status_code == 404:
                _ok(c.post(f"{base}/api/v3/core/tokens/", json={"identifier": MAIL_USER, "intent": "api", "user": user["pk"],
                                                               "expiring": False,
                                                               "description": "LABaPe address sync (changes one user's email at a time)"}),
                    "creating the token")
            _ok(c.post(f"{base}/api/v3/core/tokens/{MAIL_USER}/set_key/", json={"key": key}), "setting the token's key")
    except aa.SignInRefused as exc:
        raise ElevatedError(f"akadmin's stored password doesn't sign in ({exc}): fix that secret first") from exc
    put_secret(db, PREFIX + MAILER, key)
    if works(db, MAILER) is not True:
        raise ElevatedError("the address account's key was stored but Authentik doesn't accept it")
    if log is not None:
        log.write("labape: made the Authentik address account labape-mailer (role labape-mail-sync, no permissions until a user is granted)\n")
    return "made the address account"


def grant_user(db: Session, username: str) -> str:
    """Let the address account see and change this one user. Returns "" when done, else why not. Never grants an
    administrator (a superuser, or a member of a group that makes one): that would be a way into their account."""
    password = get_secret(db, aa.SECRET)
    if not password:
        return "akadmin's password isn't stored, so the address account can't be given this user."
    base, verify = _where(db)
    try:
        with aa.admin_client(base, password, verify=verify) as c:
            users = c.get(f"{base}/api/v3/core/users/", params={"username": username}).json().get("results", [])
            user = next((u for u in users if str(u.get("username", "")).lower() == username.lower()), None)
            if user is None:
                return f"Authentik has no account {username}."
            if user.get("is_superuser"):
                return f"{username} is an Authentik administrator: set the address there by hand (LABaPe never grants that)."
            roles = c.get(f"{base}/api/v3/rbac/roles/", params={"name": MAIL_ROLE}).json().get("results", [])
            role = next((r for r in roles if r["name"] == MAIL_ROLE), None)
            if role is None:
                return "the address account's role is missing."
            r = c.post(f"{base}/api/v3/rbac/permissions/assigned_by_roles/{role['pk']}/assign/",
                       json={"permissions": ["authentik_core.view_user", "authentik_core.change_user"],
                             "model": "authentik_core.user", "object_pk": str(user["pk"])})
            if r.status_code >= 300:
                return f"Authentik refused to give the address account {username} (HTTP {r.status_code})."
    except aa.SignInRefused:
        return "akadmin's stored password doesn't sign in."
    except httpx.HTTPError as exc:
        return f"Authentik couldn't be reached ({type(exc).__name__})."
    return ""

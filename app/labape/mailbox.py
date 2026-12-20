"""The stack's mailbox server, Stalwart (Planning_Mail-Server M2b-M2d, design §95).

Mailpit stays the stack's test inbox (design §52). Stalwart (compose service `labape-mailbox`, profile `mailbox`, off until
Admin -> Mail sets it up) gives each user whose address is in the stack's internal domain a real mailbox, read over IMAPS
and sent through submission. LABaPe manages it through Stalwart's JMAP management API:

- **Set-up:** the update agent starts the container; the first time, LABaPe signs in with a one-off recovery password (a
  file the compose service reads), runs `x:Bootstrap/set` and keeps the permanent administrator's secret, which the
  server returns once, in the secret store.
- **Every few minutes in the worker:** the platform CA's certificate, one account per user (a random password nobody
  knows: people sign in with an app password that LABaPe creates and shows once, or with OIDC), a `postmaster` account that
  receives the catch-all, and a Sieve forward script for users with a forward-to address.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import appsettings, update
from .models import Setting, User
from .security import get_secret, put_secret

log = logging.getLogger(__name__)
KEY = "mailbox"
STATUS_KEY = "mailbox_status"
ADMIN_SECRET = "mailbox/admin"
SERVICE = "labape-mailbox"
OWN_SECRET = "mailbox/own-mail"     # the app password LABaPe sends its own mail with (question 257)
OWN_NAME = "labape"
SCRIPT = "labape-forward"          # a user's script is named for its content: labape-forward-<hash>
EVERY_SECONDS = 120
USING = ["urn:ietf:params:jmap:core", "urn:stalwart:jmap", "urn:ietf:params:jmap:sieve"]
CERT_DAYS = 30
RENEW_DAYS = 10
_last = 0.0


class MailboxError(RuntimeError):
    pass


def url() -> str:
    return os.environ.get("LABAPE_MAILBOX_URL", f"http://{SERVICE}:8080").rstrip("/")


def available() -> bool:
    """This stack's compose file knows the mailbox service (its address is set); a CLI or test install doesn't."""
    return bool(os.environ.get("LABAPE_MAILBOX_URL"))


def recovery_file() -> Path:
    return update.folder() / "mailbox" / "recovery.env"


# --- settings -------------------------------------------------------------------------------

def config(db: Session) -> dict:
    row = db.get(Setting, KEY)
    c = dict(row.value or {}) if row else {}
    return {"enabled": bool(c.get("enabled", False)), "hostname": c.get("hostname", ""), "bootstrapped": bool(c.get("bootstrapped", False)),
            "restarted": bool(c.get("restarted", False)),
            "catch_all": bool(c.get("catch_all", True)), "bind": c.get("bind", ""), "relay": c.get("relay", ""), "own_mail": bool(c.get("own_mail", False)),
            "owners": dict(c.get("owners") or {})}


def save(db: Session, c: dict) -> None:
    row = db.get(Setting, KEY)
    if row is None:
        db.add(Setting(key=KEY, value=c))
    else:
        row.value = c
    db.commit()


def domain(db: Session) -> str:
    return appsettings.get(db, "stack_mail").internal_domain.strip().lower()


def default_hostname(db: Session) -> str:
    d = domain(db)
    return f"mail.{d}" if d else ""


def check_hostname(name: str) -> str:
    name = name.strip().lower()
    if not re.fullmatch(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z0-9]([a-z0-9-]*[a-z0-9])?", name):
        raise MailboxError("the mail server's name must be a host name such as mail.example.test")
    return name


# --- JMAP -----------------------------------------------------------------------------------

class Jmap:
    """Stalwart's management API: JMAP with its own `x:` object types, HTTP Basic."""

    def __init__(self, user: str, password: str, base: str | None = None, timeout: float = 20):
        self.base = (base or url()).rstrip("/")
        self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
        self.timeout = timeout
        self._account = ""

    def _post(self, body: dict) -> dict:
        try:
            r = httpx.post(f"{self.base}/jmap/", json=body, headers={"Authorization": self.auth}, timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise MailboxError(f"the mail server didn't answer: {exc}") from exc
        if r.status_code == 401:
            raise MailboxError("the mail server refused LABaPe's administrator login")
        if r.status_code >= 400:
            raise MailboxError(f"the mail server answered {r.status_code}: {r.text[:200]}")
        return r.json()

    def account(self) -> str:
        if not self._account:
            try:
                r = httpx.get(f"{self.base}/jmap/session", headers={"Authorization": self.auth}, timeout=self.timeout)
            except httpx.HTTPError as exc:
                raise MailboxError(f"the mail server didn't answer: {exc}") from exc
            if r.status_code == 401:
                raise MailboxError("the mail server refused LABaPe's administrator login")
            r.raise_for_status()
            s = r.json()
            self._account = (s.get("primaryAccounts") or {}).get("urn:ietf:params:jmap:mail") or next(iter(s["accounts"]))
        return self._account

    def call(self, method: str, args: dict, account: str | None = None) -> dict:
        """One method; raises on a JMAP error and returns its arguments."""
        data = self._post({"using": USING, "methodCalls": [[method, {"accountId": account or self.account(), **args}, "0"]]})
        name, out = data["methodResponses"][0][0], data["methodResponses"][0][1]
        if name == "error":
            raise MailboxError(f"{method}: {out.get('type')} {out.get('description', '')}".strip())
        return out

    def get(self, obj: str, account: str | None = None, ids=None, properties: list[str] | None = None) -> list[dict]:
        args: dict = {"ids": ids}
        if properties:
            args["properties"] = properties
        return self.call(f"{obj}/get", args, account).get("list", [])

    def upload(self, account: str, data: bytes, kind: str = "application/sieve") -> str:
        """Store a blob in the user's account (a Sieve script's text goes in this way) and return its id."""
        try:
            r = httpx.post(f"{self.base}/jmap/upload/{account}/", content=data, timeout=self.timeout,
                           headers={"Authorization": self.auth, "Content-Type": kind})
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise MailboxError(f"the mail server refused an upload: {exc}") from exc
        return r.json()["blobId"]

    def mine(self, obj: str, account: str, properties: list[str] | None = None) -> list[dict]:
        """The objects of one user's account, listed with `query`, which is scoped to the account."""
        ids = self.call(f"{obj}/query", {}, account).get("ids", [])
        return self.get(obj, account, ids=ids, properties=properties) if ids else []

    def set(self, obj: str, account: str | None = None, **parts) -> dict:
        """create / update / destroy; a rejected item raises with the server's reason."""
        out = self.call(f"{obj}/set", {k: v for k, v in parts.items() if v}, account)
        for kind in ("notCreated", "notUpdated", "notDestroyed"):
            for key, err in (out.get(kind) or {}).items():
                raise MailboxError(f"{obj} {key}: {err.get('type')} {err.get('description', '')} {err.get('properties', '')}".strip())
        return out


def admin_login(db: Session, c: dict | None = None) -> Jmap:
    c = c or config(db)
    secret = get_secret(db, ADMIN_SECRET)
    if not secret or not c["hostname"]:
        raise MailboxError("the mail server isn't set up yet")
    return Jmap(f"admin@{domain(db)}", secret)


# --- agent ----------------------------------------------------------------------------------

def queue(op: str, actor: str, **extra) -> dict:
    if op not in ("enable", "disable", "restart", "name"):
        raise MailboxError(f"unknown operation {op!r}")
    if not update.agent_installed():
        raise MailboxError("the update agent isn't installed on this host: run `docker compose --profile mailbox up -d labape-mailbox` in container/")
    if update.busy():
        raise MailboxError("the update agent is busy with something else; try again when it has finished")
    return update.write_request("mailbox", op, actor, **extra)


def _write_recovery() -> None:
    f = recovery_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(f"STALWART_RECOVERY_ADMIN=admin:{secrets.token_urlsafe(24)}\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, f)


def _recovery_password() -> str | None:
    try:
        for line in recovery_file().read_text(encoding="utf-8").splitlines():
            if line.startswith("STALWART_RECOVERY_ADMIN=admin:"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return None


def enable(db: Session, actor: str, hostname: str = "", bind: str = "") -> dict:
    d = domain(db)
    if not d:
        raise MailboxError("set the internal email domain first (Admin -> Mail)")
    c = config(db)
    name = check_hostname(hostname or c["hostname"] or default_hostname(db))
    if bind and not re.fullmatch(r"(\d{1,3}\.){3}\d{1,3}", bind):
        raise MailboxError("the address to listen on must be an IPv4 address")
    if not c["bootstrapped"]:
        _write_recovery()
    req = queue("enable", actor, hostname=name, **({"address": bind} if bind else {}))
    save(db, {**c, "enabled": True, "hostname": name, "bind": bind or c["bind"]})
    return req


def disable(db: Session, actor: str) -> dict:
    req = queue("disable", actor)
    save(db, {**config(db), "enabled": False})
    return req


# --- the server's own state ------------------------------------------------------------------

def bootstrap(db: Session) -> bool:
    """First start: configure the server with its name and domain; keeps the permanent administrator's secret.
    True once it is done (or was)."""
    c = config(db)
    if c["bootstrapped"]:
        return True
    pw = _recovery_password()
    if not pw:
        raise MailboxError("no recovery password for the first sign-in: switch the mail server off and on again")
    j = Jmap("admin", pw)
    out = j.call("x:Bootstrap/set", {"update": {"singleton": {
        "defaultHostname": c["hostname"], "defaultDomain": domain(db),
        "requestTlsCertificate": False, "generateDkimKeys": False}}})
    bad = (out.get("notUpdated") or {}).get("singleton")
    if bad:
        hint = (" Stalwart only takes a domain whose last label is a registered top-level domain or one of .local, .lan, .internal, .test, "
                ".example, .corp: change the internal email domain.") if "domain" in str(bad.get("description", "")).lower() else ""
        raise MailboxError(f"the mail server refused its settings: {bad.get('description', bad.get('type', ''))}.{hint}")
    got = (out.get("updated") or {}).get("singleton") or {}
    if not got.get("secret"):
        raise MailboxError("the mail server didn't return its administrator's secret (already set up by hand?)")
    put_secret(db, ADMIN_SECRET, got["secret"])
    put_secret(db, OWN_SECRET, "")             # a fresh server knows no app passwords
    save(db, {**c, "bootstrapped": True, "restarted": False, "relay": ""})
    try:
        recovery_file().unlink()
    except OSError:
        pass
    return True


def _domain_id(j: Jmap, name: str) -> str:
    for d in j.get("x:Domain", ids=None, properties=["name"]):
        if d.get("name", "").lower() == name:
            return d["id"]
    raise MailboxError(f"the mail server has no domain {name}")


def wanted(db: Session) -> dict[str, User]:
    """account name -> the user: those whose address is in the internal domain and who aren't disabled."""
    d = domain(db)
    out: dict[str, User] = {}
    for u in db.scalars(select(User).where(User.email != "")):
        local, _, dom = u.email.strip().lower().partition("@")
        if dom == d and local and re.fullmatch(r"[a-z0-9._%+-]+", local):
            out.setdefault(local, u)
    return out


def _forward_script(to: str) -> str:
    return f'require ["copy"];\nredirect :copy "{to}";\n'


def set_forward(j: Jmap, account: str, to: str) -> bool:
    """Make the user's active Sieve script copy their mail to `to` ("" removes it). Uses the user's own JMAP Sieve scripts:
    `x:SieveUserScript` is a list of global scripts, not the user's (found live). The script is named for its text, so a
    changed address makes a new one. Returns whether anything changed."""
    want = f"{SCRIPT}-{hashlib.sha1(to.encode()).hexdigest()[:10]}" if to else ""
    mine = [x for x in j.call("SieveScript/get", {"ids": None, "properties": ["name", "isActive"]}, account).get("list", [])
            if str(x.get("name", "")).startswith(SCRIPT)]
    if want and any(x["name"] == want and x.get("isActive") for x in mine):
        return False
    if not want and not mine:
        return False
    args: dict = {}
    if want:
        blob = j.upload(account, _forward_script(to).encode())
        args["create"] = {"s": {"name": want, "blobId": blob}}
        args["onSuccessActivateScript"] = "#s"
    else:
        _sieve_set(j, account, {"onSuccessDeactivateScript": True})       # an active script can't be destroyed
        _sieve_set(j, account, {"destroy": [x["id"] for x in mine]})
        return True
    _sieve_set(j, account, args)
    if want and any(x["name"] != want for x in mine):         # the old script is destroyed once the new one is active
        _sieve_set(j, account, {"destroy": [x["id"] for x in mine if x["name"] != want]})
    return True


def _sieve_set(j: Jmap, account: str, args: dict) -> None:
    out = j.call("SieveScript/set", args, account)
    for kind in ("notCreated", "notDestroyed"):
        for key, err in (out.get(kind) or {}).items():
            raise MailboxError(f"Sieve script {key}: {err.get('type')} {err.get('description', '')}".strip())


def _rename_accounts(db: Session, j: Jmap, c: dict, want: dict[str, User], existing: dict[str, dict]) -> int:
    """A user whose address changed keeps their mailbox: the account they had is renamed, not left behind with a new one
    made beside it. `owners` (user id -> account name) is what was last made for each user; if the server refuses a rename
    the new account is made as before and the old one stays."""
    owners = dict(c.get("owners") or {})
    renamed = 0
    for name, u in want.items():
        if u is None:
            continue
        old = owners.get(str(u.id))
        if old and old != name and name not in existing and old in existing and old not in want:
            try:
                j.set("x:Account", update={existing[old]["id"]: {"name": name}})
            except MailboxError as exc:
                log.warning("mailbox %s was not renamed to %s: %s", old, name, exc)
            else:
                existing[name] = existing.pop(old)
                renamed += 1
        owners[str(u.id)] = name
    if owners != (c.get("owners") or {}):
        c["owners"] = owners
        save(db, {**config(db), "owners": owners})
    return renamed


def sync_accounts(db: Session, j: Jmap, c: dict) -> dict:
    """Create the missing accounts, keep forwards and the catch-all; returns counts."""
    dom = domain(db)
    dom_id = _domain_id(j, dom)
    existing = {a["name"].lower(): a for a in j.get("x:Account", ids=None, properties=["name", "description", "@type"])
                if a.get("@type", "User") == "User"}
    want = wanted(db)
    if c["catch_all"]:
        want.setdefault("postmaster", None)       # type: ignore[arg-type]
    if c["own_mail"]:
        want.setdefault(OWN_NAME, None)           # type: ignore[arg-type]
    created = 0
    renamed = _rename_accounts(db, j, c, want, existing)
    for name, u in want.items():
        if name in existing:
            continue
        desc = (u.display_name or u.username) if u else ("LABaPe's own mail" if name == OWN_NAME else "Catch-all (LABaPe)")
        j.set("x:Account", create={"n": {"@type": "User", "name": name, "domainId": dom_id, "description": desc,
                                         "credentials": {"0": {"@type": "Password", "secret": secrets.token_urlsafe(32)}}}})
        created += 1
    if created:
        existing = {a["name"].lower(): a for a in j.get("x:Account", ids=None, properties=["name", "@type"]) if a.get("@type", "User") == "User"}
    forwards = 0
    for name, u in want.items():
        acct = existing.get(name)
        if not acct:
            continue
        desired = u.forward_to.strip() if u and u.forward_to and u.disabled_at is None else ""
        if set_forward(j, acct["id"], desired):
            forwards += 1
        if u and u.disabled_at is not None:         # a disabled user's app passwords stop working
            ids = [p["id"] for p in j.mine("x:AppPassword", acct["id"], ["description"])]
            if ids:
                j.set("x:AppPassword", account=acct["id"], destroy=ids)
    if c["own_mail"] and not get_secret(db, OWN_SECRET) and OWN_NAME in existing:
        made = (j.set("x:AppPassword", account=existing[OWN_NAME]["id"], create={"p": {"description": "LABaPe's own mail"}})
                .get("created") or {}).get("p") or {}
        if made.get("secret"):
            put_secret(db, OWN_SECRET, made["secret"])
    dom_row = j.get("x:Domain", ids=[dom_id], properties=["catchAllAddress"])[0]
    target = f"postmaster@{dom}" if c["catch_all"] else None
    if (dom_row.get("catchAllAddress") or None) != target:
        j.set("x:Domain", update={dom_id: {"catchAllAddress": target}})
    return {"accounts": len(existing), "created": created, "renamed": renamed, "forwards": forwards}


def smtp_for(db: Session):
    """The outgoing mail server for LABaPe's own mail (alerts, job and lease emails): this stack's mailbox server when
    the switch is on and it holds LABaPe's app password, else Settings -> Email. The From address becomes the account's own
    (labape@<internal domain>): the server refuses any other sender. Returns (settings, password). The server
    relays outside addresses through Settings -> Email itself (`ensure_relay`)."""
    cfg = appsettings.get(db, "smtp")
    password = get_secret(db, appsettings.SMTP_PASSWORD_SECRET) or ""
    c = config(db)
    own = get_secret(db, OWN_SECRET) if c["own_mail"] and c["enabled"] and c["bootstrapped"] else ""
    d = domain(db)
    if not (own and d):
        return cfg, password
    return cfg.model_copy(update={"enabled": True, "host": SERVICE, "port": 465, "security": "ssl", "username": f"{OWN_NAME}@{d}",
                                  "from_address": f"{OWN_NAME}@{d}"}), own       # the server accepts only the account's own sender


def handles_forward(db: Session) -> bool:
    """Forwarding is done in the server: the Mailpit copier (mailforward.py) steps aside."""
    c = config(db)
    return c["enabled"] and c["bootstrapped"]


def _account_of(db: Session, j: Jmap, user: User) -> tuple[str, dict]:
    """The user's mailbox name and its account in the server (made now when it is missing)."""
    name = next((n for n, u in wanted(db).items() if u.id == user.id), "")
    if not name:
        raise MailboxError("this user has no address in the internal domain, so no mailbox")
    if user.disabled_at is not None:
        raise MailboxError("this user is disabled")
    acct = next((a for a in j.get("x:Account", ids=None, properties=["name"]) if a["name"].lower() == name), None)
    if not acct:
        sync_accounts(db, j, config(db))
        acct = next((a for a in j.get("x:Account", ids=None, properties=["name"]) if a["name"].lower() == name), None)
    if not acct:
        raise MailboxError("the mailbox doesn't exist yet; try again in a minute")
    return name, acct


def create_app_password(db: Session, user: User, description: str = "mail client") -> dict:
    """A new app password for the user's mailbox; the secret is generated by the server and returned once."""
    j = admin_login(db)
    name, acct = _account_of(db, j, user)
    out = j.set("x:AppPassword", account=acct["id"], create={"p": {"description": description[:80]}})
    made = (out.get("created") or {}).get("p") or {}
    return {"username": f"{name}@{domain(db)}", "password": made.get("secret", ""), "host": config(db)["hostname"]}


APP_PASSWORD_LIMIT = 5          # the server's own limit per account


def list_app_passwords(db: Session, user: User) -> dict:
    """The user's app passwords (their ids and descriptions; a secret is never readable again) and the server's limit."""
    j = admin_login(db)
    _, acct = _account_of(db, j, user)
    items = [{"id": p["id"], "description": p.get("description", "")} for p in j.mine("x:AppPassword", acct["id"], ["description"])]
    return {"items": items, "limit": APP_PASSWORD_LIMIT}


def revoke_app_password(db: Session, user: User, pid: str) -> str:
    """Remove one of the user's app passwords; returns its description. Only an id that is the user's own is accepted."""
    j = admin_login(db)
    _, acct = _account_of(db, j, user)
    mine = {p["id"]: p.get("description", "") for p in j.mine("x:AppPassword", acct["id"], ["description"])}
    if pid not in mine:
        raise MailboxError("no such app password")
    j.set("x:AppPassword", account=acct["id"], destroy=[pid])
    return mine[pid]


# --- certificate ----------------------------------------------------------------------------

def _cert_state(j: Jmap, names: set[str]) -> tuple[str, dt.datetime | None]:
    for c in j.get("x:Certificate", ids=None, properties=["subjectAlternativeNames", "notValidAfter"]):
        if set(c.get("subjectAlternativeNames") or []) == names:
            try:
                return c["id"], dt.datetime.fromisoformat(c["notValidAfter"].replace("Z", "+00:00"))
            except (KeyError, ValueError):
                return c["id"], None
    return "", None


def _drop_stale_certificates(j: Jmap, names: set[str]) -> None:
    """A certificate this server made for another name (the name was changed) is removed, so only the current one stays."""
    stale = [c["id"] for c in j.get("x:Certificate", ids=None, properties=["subjectAlternativeNames"])
             if SERVICE in (c.get("subjectAlternativeNames") or []) and set(c.get("subjectAlternativeNames") or []) != names]
    if stale:
        j.set("x:Certificate", destroy=stale)


def set_hostname(db: Session, name: str, actor: str = "system") -> str:
    """Change the name mail clients use (Admin -> Mail): the next pass issues a certificate for it and drops the old one.
    The name has to resolve to this stack in DNS (Admin -> DNS can do that)."""
    name = check_hostname(name)
    c = config(db)
    if not c["enabled"]:
        raise MailboxError("set the mail server up first; its name is chosen there")
    if name != c["hostname"]:
        save(db, {**c, "hostname": name})
    try:                       # the web address (a redirect to My mailbox) follows; the mail itself doesn't wait for it
        queue("name", actor, hostname=name)
    except MailboxError as exc:
        log.warning("the web address for the mail server's name wasn't queued: %s", exc)
    return name


def ensure_certificate(db: Session, j: Jmap, c: dict) -> str:
    """Issue the server's certificate from the platform CA and give it to Stalwart; renewed 10 days before it ends."""
    from . import ca, syslogstack
    if not ca.configured():
        return "the platform CA isn't set up; the mail server uses its own certificate"
    names = {c["hostname"], SERVICE, "localhost"}
    _drop_stale_certificates(j, names)
    cid, expires = _cert_state(j, names)
    if cid and expires and expires > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=RENEW_DAYS):
        return ""
    key, csr = syslogstack.make_csr(c["hostname"], sorted(names))
    chain = ca.sign(csr, hours=CERT_DAYS * 24)
    body = {"certificate": {"@type": "Text", "value": chain}, "privateKey": {"@type": "Text", "secret": key.decode()}}
    if cid:                               # a certificate's names and dates come from its PEM: renewing replaces it
        j.set("x:Certificate", destroy=[cid])
    j.set("x:Certificate", create={"c": body})
    j.set("x:Action", create={"r": {"@type": "ReloadTlsCertificates"}})     # new certificates are read only when asked
    return ""


def ensure_settings(j: Jmap) -> None:
    """An internal-only server has no use for the spam filter, which put every message from an unauthenticated
    sender (LABaPe's own alerts) into Junk. Settings are read again only when asked."""
    cur = j.get("x:SpamSettings", ids=["singleton"], properties=["enable"])
    if cur and cur[0].get("enable"):
        j.set("x:SpamSettings", update={"singleton": {"enable": False}})
        j.set("x:Action", create={"r": {"@type": "ReloadSettings"}})


RELAY_ROUTE = "labape-relay"
_LOCAL_THEN_RELAY = {"else": f"'{RELAY_ROUTE}'", "match": {"0": {"if": "is_local_domain(rcpt_domain)", "then": "'local'"}}}
_DEFAULT_ROUTE = {"else": "'mx'", "match": {"0": {"if": "is_local_domain(rcpt_domain)", "then": "'local'"}}}


def ensure_relay(db: Session, j: Jmap, c: dict) -> str:
    """Send mail for addresses outside the lab through the stack's outgoing mail server (Settings -> Email), the one
    the copier and LABaPe's own alerts use (question 257). The server has no relay of its own, so a forward to an
    outside address would otherwise try to reach the other domain's mail server directly. Returns the new signature
    to remember ("" when relaying is off); only touches the server when the settings changed."""
    cfg = appsettings.get(db, "smtp")
    password = get_secret(db, appsettings.SMTP_PASSWORD_SECRET) or ""
    want = cfg.enabled and bool(cfg.host)
    sig = hashlib.sha256(json.dumps([cfg.host, cfg.port, cfg.security, cfg.username, password]).encode()).hexdigest() if want else ""
    if sig == c.get("relay", ""):
        return sig
    routes = {r.get("name"): r for r in j.get("x:MtaRoute", properties=["name"])}
    existing = routes.get(RELAY_ROUTE)
    if want:
        body = {"@type": "Relay", "name": RELAY_ROUTE, "description": "LABaPe: Settings -> Email", "host": cfg.host,
                "port": cfg.port, "protocol": "smtp", "implicitTls": cfg.security == "ssl",
                "auth": ({"@type": "Basic", "username": cfg.username, "secret": {"@type": "Value", "secret": password}}
                         if cfg.username else {"@type": "None"})}
        if existing:
            j.set("x:MtaRoute", update={existing["id"]: {k: v for k, v in body.items() if k not in ("@type", "name")}})
        else:
            j.set("x:MtaRoute", create={"r": body})
        j.set("x:MtaOutboundStrategy", update={"singleton": {"route": _LOCAL_THEN_RELAY}})
    else:
        j.set("x:MtaOutboundStrategy", update={"singleton": {"route": _DEFAULT_ROUTE}})
        if existing:
            j.set("x:MtaRoute", destroy=[existing["id"]])
    j.set("x:Action", create={"r": {"@type": "ReloadSettings"}})
    return sig


# --- status and the worker ---------------------------------------------------------------------

def health(db: Session) -> dict | None:
    c = config(db)
    if not c["enabled"]:
        return None
    st = db.get(Setting, STATUS_KEY)
    return dict((st.value if st else {}) or {})


def status(db: Session) -> dict:
    c = config(db)
    s = health(db) or {}
    return {"available": available(), "enabled": c["enabled"], "hostname": c["hostname"] or default_hostname(db), "domain": domain(db),
            "bootstrapped": c["bootstrapped"], "catch_all": c["catch_all"], "bind": c["bind"], "own_mail": c["own_mail"],
            "own_mail_ready": bool(get_secret(db, OWN_SECRET)),
            "ok": bool(s.get("ok")), "error": s.get("error", ""), "note": s.get("note", ""), "at": s.get("at", ""),
            "accounts": s.get("accounts", 0), "agent_installed": update.agent_installed()}


def _set_status(db: Session, **value) -> None:
    value["at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    row = db.get(Setting, STATUS_KEY)
    if row is None:
        db.add(Setting(key=STATUS_KEY, value=value))
    else:
        row.value = value
    db.commit()


def sync(db: Session) -> dict:
    """One pass: bootstrap if needed, certificate, accounts. Records the outcome for the page and the self-check."""
    c = config(db)
    try:
        bootstrap(db)
        c = config(db)
        if not c.get("restarted"):
            # Stalwart leaves its bootstrap mode (and opens the mail ports) only after a restart.
            queue("restart", "system", hostname=c["hostname"])
            save(db, {**c, "restarted": True})
            _set_status(db, ok=False, note="restarting the mail server after its first set-up")
            return {"ok": False, "error": "restarting"}
        j = admin_login(db, c)
        note = ensure_certificate(db, j, c)
        ensure_settings(j)
        sig = ensure_relay(db, j, c)
        if sig != c.get("relay", ""):
            save(db, {**config(db), "relay": sig})
        out = sync_accounts(db, j, c)
        _set_status(db, ok=True, note=note, **out)
        return {"ok": True, **out}
    except (MailboxError, httpx.HTTPError, KeyError, ValueError) as exc:
        _set_status(db, ok=False, error=str(exc)[:400])
        return {"ok": False, "error": str(exc)}


def tick(db: Session) -> None:
    global _last
    if not available() or time.monotonic() - _last < EVERY_SECONDS:
        return
    _last = time.monotonic()
    if not config(db)["enabled"]:
        return
    try:
        sync(db)
    except Exception:  # noqa: BLE001 — the worker's other work goes on
        log.exception("mailbox sync failed")


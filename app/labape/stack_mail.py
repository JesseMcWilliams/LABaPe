"""The stack's own mail server, Mailpit (design §52).

Every stack runs Mailpit (container/compose.yaml `labape-mailpit`): it accepts mail from the stack on port
1025, keeps it, and shows it in a web page (Admin -> Mail opens it, behind Caddy at /mail/ for admins).
LABaPe's Settings -> Email points at it by default, so alerts and job emails are caught and can be read
without any mail account.

Forwarding mail outside is Mailpit's relay. Mailpit reads its relay options only at start, so LABaPe writes
them into a folder it shares with the Mailpit container (`LABAPE_MAILPIT_CONFIG`, volume
labape-mailpit-config) as `mailpit.env` (which options, plus a revision) and `relay.yaml` (the upstream
server and its login), and container/mailpit/supervise.sh restarts Mailpit within seconds. The revision is
a hash of what was written; Mailpit leaves the same one in `applied` once it runs with it.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import appsettings
from .models import User
from .security import get_secret

log = logging.getLogger(__name__)
PASSWORD_SECRET = "settings/stack_mail_password"


def config_dir() -> Path:
    return Path(os.environ.get("LABAPE_MAILPIT_CONFIG", "/var/lib/labape-mailpit"))


def available() -> bool:
    """This stack runs Mailpit (its compose file sets the address; a CLI or test install doesn't)."""
    return bool(os.environ.get("LABAPE_MAIL_HOST"))


def mailpit_url() -> str:
    return os.environ.get("LABAPE_MAILPIT_URL", "http://labape-mailpit:8025/mail").rstrip("/")


def relay_regex(allow: list[str]) -> str:
    """Mailpit's --smtp-relay-matching (Go syntax): a recipient that is one of the addresses or in one of the
    @domains, any case."""
    parts = [(re.escape(a) + "$") if a.startswith("@") else ("^" + re.escape(a) + "$") for a in sorted(set(allow))]
    return "(?i)(" + "|".join(parts) + ")" if parts else ""


def default_address(db: Session, username: str) -> str:
    """username@<internal domain> for a user who signed in with no address; empty when there is no domain or the
    name can't be the local part of one (Planning_User-Email U1)."""
    domain = appsettings.get(db, "stack_mail").internal_domain
    return f"{username}@{domain}" if domain and re.fullmatch(r"[A-Za-z0-9._%+-]+", username or "") else ""


def forwarded_addresses(db: Session) -> list[str]:
    """Addresses of the users whose mail is forwarded outside (Planning_User-Email U2)."""
    rows = list(db.scalars(select(User.email).where(User.forward_mail.is_(True), User.disabled_at.is_(None))))
    rows += db.scalars(select(User.forward_to).where(User.forward_to != "", User.disabled_at.is_(None)))   # U3's copies go out through Mailpit too
    return sorted({e.strip().lower() for e in rows if e and re.fullmatch(r"[^@\s]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", e.strip())})


def render(cfg: appsettings.StackMailSettings, password: str, extra_allow: list[str] | None = None) -> tuple[str, str | None]:
    """(mailpit.env, relay.yaml or None) for these settings; the env's first line carries the revision.
    `extra_allow` are the forwarded users' addresses, matched on top of the settings' own list."""
    relay = cfg.relay and bool(cfg.host)
    lines = [f"MP_MAX_MESSAGES={cfg.keep_messages}", f"MP_MAX_AGE={cfg.keep_days}d"]
    relay_yaml = None
    if relay:
        data: dict = {"host": cfg.host, "port": cfg.port}
        if cfg.security == "starttls":
            data["starttls"] = True
        elif cfg.security == "ssl":
            data["tls"] = True
        if not cfg.verify_tls:
            data["allow-insecure"] = True
        if cfg.username:
            data.update({"auth": cfg.auth, "username": cfg.username, "password": password})
        if cfg.override_from:
            data["override-from"] = cfg.override_from
        relay_yaml = yaml.safe_dump(data, sort_keys=False)
        lines.append("MP_SMTP_RELAY_CONFIG=/config/relay.yaml")
        if cfg.forward == "all":
            lines.append("MP_SMTP_RELAY_ALL=true")
        elif cfg.allow or extra_allow:
            lines.append(f"MP_SMTP_RELAY_MATCHING={relay_regex(list(cfg.allow) + list(extra_allow or []))}")
    body = "\n".join(lines) + "\n"
    rev = hashlib.sha256((body + (relay_yaml or "")).encode()).hexdigest()[:12]
    return f"# Written by LABaPe (stack_mail.apply); Mailpit's supervisor reads it. Do not edit.\nLABAPE_REV={rev}\n{body}", relay_yaml


def _write(path: Path, text: str | None, mode: int = 0o600) -> bool:
    if text is None:
        if path.exists():
            path.unlink()
            return True
        return False
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    return True


def apply(db: Session) -> bool:
    """Write Mailpit's options from the settings; True when something changed (Mailpit restarts by itself)."""
    d = config_dir()
    if not d.is_dir():
        return False
    cfg = appsettings.get(db, "stack_mail")
    env, relay = render(cfg, get_secret(db, PASSWORD_SECRET) or "", forwarded_addresses(db))
    changed = _write(d / "relay.yaml", relay)
    changed = _write(d / "mailpit.env", env, 0o644) or changed
    return changed


def wanted_revision() -> str:
    try:
        for line in (config_dir() / "mailpit.env").read_text(encoding="utf-8").splitlines():
            if line.startswith("LABAPE_REV="):
                return line.split("=", 1)[1]
    except OSError:
        pass
    return ""


def applied_revision() -> str:
    try:
        return (config_dir() / "applied").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def mail_domain() -> str:
    host = urlsplit(os.environ.get("LABAPE_PUBLIC_URL", "")).hostname or ""
    return host if host and not re.fullmatch(r"[0-9.:]+", host) else "labape.local"


def email_defaults(current: appsettings.SmtpSettings) -> appsettings.SmtpSettings:
    """Settings -> Email pointed at the stack's Mailpit (keeping the From address and the job-mail switch)."""
    domain = mail_domain()
    return current.model_copy(update={
        "enabled": True, "host": os.environ.get("LABAPE_MAIL_HOST", "labape-mailpit"),
        "port": int(os.environ.get("LABAPE_MAIL_PORT", "1025")), "security": "none", "username": "",
        "from_address": current.from_address if "@" in current.from_address else f"labape@{domain}"})


def uses_mailpit(cfg: appsettings.SmtpSettings) -> bool:
    return cfg.enabled and cfg.host == os.environ.get("LABAPE_MAIL_HOST", "labape-mailpit")


def startup(db: Session) -> list[str]:
    """At every start: Settings -> Email goes to Mailpit if nobody ever set it up (off, and no server named: a
    saved row of defaults counts as never set up), and Mailpit gets its options. A server an admin named, even
    if Email is off, is left alone."""
    done = []
    if not available():
        return done
    smtp = appsettings.get(db, "smtp")
    if not smtp.enabled and not smtp.host:
        appsettings.put(db, "smtp", email_defaults(smtp))
        done.append("Settings -> Email now sends through the stack's Mailpit")
        mon = appsettings.get(db, "monitoring")
        if not mon.email_to:                      # alerts land in Mailpit's inbox until someone names real recipients
            appsettings.put(db, "monitoring", mon.model_copy(update={"email_to": [f"alerts@{mail_domain()}"]}))
            done.append("Monitoring alerts go to the Mailpit inbox")
    try:
        if apply(db):
            done.append("Mailpit's options written")
    except OSError as exc:
        log.warning("stack mail: couldn't write Mailpit's options: %s", exc)
    return done


def listen_state() -> str:
    """The address Mailpit's SMTP port is published on, as the update agent last set it ('' when never set: this
    host only, the default)."""
    from . import update
    try:
        return str(json.loads((update.folder() / "mail.json").read_text(encoding="utf-8")).get("listen", ""))
    except (OSError, ValueError):
        return ""


def queue_listen(address: str, actor: str) -> dict:
    """Ask the update agent to publish Mailpit's SMTP port on the address (an IPv4 address; 127.0.0.1: this host only)."""
    from . import update
    if not re.fullmatch(r"(\d{1,3}\.){3}\d{1,3}", address) or any(int(x) > 255 for x in address.split(".")):
        raise ValueError("an IPv4 address, such as the stack's own")
    if not update.agent_installed():
        raise ValueError("the update agent isn't installed on this host: set LABAPE_MAIL_BIND in container/.env and recreate labape-mailpit")
    if update.busy():
        raise ValueError("the update agent is busy with something else; try again when it has finished")
    return update.write_request("mail", "listen", actor, address=address)


def status(db: Session) -> dict:
    """What the Mail page shows: is Mailpit up, what it holds, whether it runs the latest options."""
    out = {"available": available(), "reachable": False, "version": "", "messages": 0, "unread": 0, "database_bytes": 0,
           "applied": False, "ui_path": "/mail/", "error": ""}
    if not available():
        out["error"] = "This install has no Mailpit (it is part of the container stack)."
        return out
    try:
        r = httpx.get(f"{mailpit_url()}/api/v1/info", timeout=3)
        r.raise_for_status()
        info = r.json()
        out.update(reachable=True, version=str(info.get("Version", "")), messages=int(info.get("Messages", 0)),
                   unread=int(info.get("Unread", 0)), database_bytes=int(info.get("DatabaseSize", 0)))
    except (httpx.HTTPError, ValueError) as exc:
        out["error"] = f"Mailpit doesn't answer: {exc}"
    want = wanted_revision()
    out["applied"] = bool(want) and want == applied_revision()
    smtp = appsettings.get(db, "smtp")
    out["email_uses_mailpit"] = uses_mailpit(smtp)
    out["email"] = {"enabled": smtp.enabled, "host": smtp.host, "port": smtp.port, "from_address": smtp.from_address}
    out["alert_recipients"] = appsettings.get(db, "monitoring").email_to
    out["listen"] = listen_state()
    from .engine.hostadmin import stack_mail_host
    out["stack_address"] = stack_mail_host(db).rpartition(":")[0]       # what the field suggests
    return out

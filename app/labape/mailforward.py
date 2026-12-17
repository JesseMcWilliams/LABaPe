"""Copies a user's mail to an outside address (Planning_User-Email U3, questions 246-247).

Mailpit relays an address as written and can't rewrite it, so a user whose `forward_to` is set (by an admin only) gets
the mail that reaches their internal address copied to that outside address: every minute the worker lists Mailpit's
messages, and for each one addressed to such a user (not yet tagged `forwarded`, and received after the address was
set) it sends the original message to the outside address through Settings -> Email and tags it `forwarded`.

The copy carries `X-Tags: forwarded`, so when Settings -> Email points at Mailpit itself (the default) the copy is
tagged on arrival and is never forwarded again; the outside address is added to Mailpit's relay list
(`stack_mail.forwarded_addresses`) so Mailpit passes it on.
"""
from __future__ import annotations

import datetime as dt
import logging
import smtplib
import ssl
import time
from email import policy
from email.parser import BytesParser

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import appsettings, mailbox, stack_mail
from .models import User
from .security import audit, get_secret

log = logging.getLogger(__name__)
TAG = "forwarded"
EVERY_SECONDS = 55
BATCH = 100
_last = 0.0


def targets(db: Session) -> dict[str, User]:
    """internal address (lower case) -> the user whose mail is copied."""
    return {u.email.strip().lower(): u for u in db.scalars(select(User).where(User.forward_to != "", User.email != "",
                                                                              User.disabled_at.is_(None)))}


def _recipients(m: dict) -> set[str]:
    return {str(a.get("Address", "")).lower() for k in ("To", "Cc") for a in (m.get(k) or [])}


def _created(m: dict) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(m.get("Created", "")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _send(cfg: appsettings.SmtpSettings, password: str, raw: bytes, to: str, timeout: float = 20) -> None:
    msg = BytesParser(policy=policy.SMTP).parsebytes(raw)
    msg["X-Tags"] = TAG                                  # Mailpit tags the copy on arrival: no loop
    if cfg.security == "ssl":
        server = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=timeout, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(cfg.host, cfg.port, timeout=timeout)
    try:
        if cfg.security == "starttls":
            server.starttls(context=ssl.create_default_context())
        if cfg.username:
            server.login(cfg.username, password)
        server.send_message(msg, from_addr=cfg.from_address, to_addrs=[to])
    finally:
        try:
            server.quit()
        except smtplib.SMTPException:
            pass


def run(db: Session) -> int:
    """Forward what is waiting; returns how many messages were copied."""
    want = targets(db)
    if not want or not stack_mail.available() or mailbox.handles_forward(db):
        return 0       # the mailbox server forwards with Sieve (Planning_Mail-Server M2d)
    cfg = appsettings.get(db, "smtp")
    if not (cfg.enabled and cfg.host and "@" in cfg.from_address):
        return 0
    password = get_secret(db, appsettings.SMTP_PASSWORD_SECRET) or ""
    base = stack_mail.mailpit_url()
    try:
        r = httpx.get(f"{base}/api/v1/messages", params={"limit": BATCH}, timeout=10)
        r.raise_for_status()
        messages = r.json().get("messages") or []
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("mail forwarding: Mailpit didn't list its messages: %s", exc)
        return 0
    done = 0
    for m in messages:
        if TAG in (m.get("Tags") or []):
            continue
        hit = [u for a, u in want.items() if a in _recipients(m)]
        if not hit:
            continue
        created = _created(m)
        failed, copied = False, 0
        for u in hit:
            since = u.forward_since if u.forward_since is None or u.forward_since.tzinfo else u.forward_since.replace(tzinfo=dt.timezone.utc)
            if since and created and created < since:
                continue                                  # mail from before the address was set stays put
            try:
                raw = httpx.get(f"{base}/api/v1/message/{m['ID']}/raw", timeout=15)
                raw.raise_for_status()
                _send(cfg, password, raw.content, u.forward_to)
            except (httpx.HTTPError, OSError, smtplib.SMTPException, KeyError) as exc:
                log.warning("mail forwarding: %s's message %s wasn't copied: %s", u.username, m.get("ID"), exc)
                failed = True
                continue
            audit(db, "system", "user.mail.forward", object_type="user", object_id=u.id,
                  detail={"user": u.username, "to": u.forward_to, "subject": str(m.get("Subject", ""))[:120]})
            done += 1
            copied += 1
        if failed or not copied:
            continue                                      # a failure is tried again next minute; mail from before stays untagged
        try:
            httpx.put(f"{base}/api/v1/tags", json={"IDs": [m["ID"]], "Tags": sorted(set(m.get("Tags") or []) | {TAG})}, timeout=10)
        except (httpx.HTTPError, KeyError):
            pass
    return done


def tick(db: Session) -> None:
    global _last
    if time.monotonic() - _last < EVERY_SECONDS:
        return
    _last = time.monotonic()
    try:
        run(db)
    except Exception:  # noqa: BLE001 — the worker's other work goes on
        log.exception("mail forwarding failed")

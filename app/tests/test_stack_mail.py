"""The stack's own mail server, Mailpit (design §52): its options, the first-start Email defaults, the Mail page's API."""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import httpx
import pytest

from labape import appsettings, notify, stack_mail
from labape.db import session_factory
from labape.security import Principal, current_principal, get_secret

from test_api import _admin_session

ROOT = Path(__file__).resolve().parents[2]
PW = "ThisIsMy_FAKE_Password6!"


@pytest.fixture()
def mailpit(tmp_path, monkeypatch):
    monkeypatch.setenv("LABAPE_MAIL_HOST", "labape-mailpit")
    monkeypatch.setenv("LABAPE_MAIL_PORT", "1025")
    monkeypatch.setenv("LABAPE_MAILPIT_CONFIG", str(tmp_path))
    monkeypatch.setenv("LABAPE_PUBLIC_URL", "https://lab.example.test")
    return tmp_path


def _cfg(**kw):
    return appsettings.StackMailSettings(**kw)


def test_the_options_written_for_mailpit():
    env, relay = stack_mail.render(_cfg(), "")
    assert relay is None and "MP_SMTP_RELAY" not in env and "MP_MAX_MESSAGES=5000" in env and "MP_MAX_AGE=30d" in env
    assert re.search(r"^LABAPE_REV=[0-9a-f]{12}$", env, re.M)
    env, relay = stack_mail.render(_cfg(relay=True, host="smtp.example.com", port=587, username="lab", auth="login",
                                        allow=["Ops@Example.com", "@example.org"], override_from="noreply@example.com"), PW)
    assert "MP_SMTP_RELAY_CONFIG=/config/relay.yaml" in env and "MP_SMTP_RELAY_ALL" not in env
    assert "host: smtp.example.com" in relay and "starttls: true" in relay and "auth: login" in relay
    assert f"password: {PW}" in relay and "override-from: noreply@example.com" in relay and "allow-insecure" not in relay
    env, relay = stack_mail.render(_cfg(relay=True, host="mx.example.com", port=465, security="ssl", verify_tls=False,
                                        forward="all"), "")
    assert "MP_SMTP_RELAY_ALL=true" in env and "MP_SMTP_RELAY_MATCHING" not in env
    assert "tls: true" in relay and "starttls" not in relay and "allow-insecure: true" in relay and "auth" not in relay
    # Forwarding on with an empty list: the relay exists (manual release) but nothing is forwarded by itself.
    env, relay = stack_mail.render(_cfg(relay=True, host="mx.example.com"), "")
    assert "MP_SMTP_RELAY_CONFIG" in env and "MATCHING" not in env and "ALL" not in env
    # Forwarding off, even with a host saved: nothing.
    assert stack_mail.render(_cfg(relay=False, host="mx.example.com"), "")[1] is None


def test_the_recipient_pattern():
    rx = stack_mail.relay_regex(["ops@example.com", "@example.org"])
    for yes in ("ops@example.com", "OPS@Example.COM", "anyone@example.org", "a.b@example.org"):
        assert re.search(rx, yes), yes
    for no in ("ops@example.com.evil.net", "xops@example.com", "me@notexample.org", "me@example.orgx"):
        assert not re.search(rx, no), no
    assert stack_mail.relay_regex([]) == ""


def test_apply_writes_only_what_changed(db_reset, mailpit):
    with session_factory()() as db:
        assert stack_mail.apply(db) is True
        first = (mailpit / "mailpit.env").read_text()
        assert not (mailpit / "relay.yaml").exists() and stack_mail.apply(db) is False       # same again: untouched
        appsettings.put(db, "stack_mail", _cfg(relay=True, host="smtp.example.com", username="lab"))
        from labape.security import put_secret
        put_secret(db, stack_mail.PASSWORD_SECRET, PW)
        assert stack_mail.apply(db) is True
        assert (mailpit / "mailpit.env").read_text() != first and f"password: {PW}" in (mailpit / "relay.yaml").read_text()
        if os.name != "nt":
            assert (mailpit / "relay.yaml").stat().st_mode & 0o077 == 0                       # the password: owner only
        appsettings.put(db, "stack_mail", _cfg(relay=False))
        assert stack_mail.apply(db) is True and not (mailpit / "relay.yaml").exists()         # forwarding off: the file goes
        assert stack_mail.wanted_revision() and stack_mail.applied_revision() == ""
        (mailpit / "applied").write_text(stack_mail.wanted_revision() + "\n")
        assert stack_mail.applied_revision() == stack_mail.wanted_revision()


def test_first_start_points_email_at_mailpit_once(db_reset, mailpit):
    with session_factory()() as db:
        appsettings.put(db, "smtp", appsettings.SmtpSettings())               # a saved row of defaults is still "never set up"
        done = stack_mail.startup(db)
        smtp = appsettings.get(db, "smtp")
        assert (smtp.enabled, smtp.host, smtp.port, smtp.security, smtp.username) == (True, "labape-mailpit", 1025, "none", "")
        assert smtp.from_address == "labape@lab.example.test" and smtp.notify_jobs is False and len(done) == 3
        assert appsettings.get(db, "monitoring").email_to == ["alerts@lab.example.test"]
        appsettings.put(db, "smtp", smtp.model_copy(update={"enabled": False, "host": "mail.corp.test"}))   # an admin's choice
        stack_mail.startup(db)
        assert appsettings.get(db, "smtp").host == "mail.corp.test"
        assert stack_mail.uses_mailpit(smtp) and not stack_mail.uses_mailpit(appsettings.get(db, "smtp"))


def test_no_mailpit_without_the_container_stack(db_reset, monkeypatch):
    monkeypatch.delenv("LABAPE_MAIL_HOST", raising=False)
    with session_factory()() as db:
        assert stack_mail.startup(db) == [] and appsettings.get(db, "smtp").host == ""
        assert stack_mail.status(db)["available"] is False


def test_status_reads_mailpit(db_reset, mailpit, monkeypatch):
    seen = []

    def fake_get(url, timeout):
        seen.append(url)
        return httpx.Response(200, json={"Version": "v1.31.5", "Messages": 7, "Unread": 2, "DatabaseSize": 2097152},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(stack_mail.httpx, "get", fake_get)
    with session_factory()() as db:
        stack_mail.startup(db)
        s = stack_mail.status(db)
        assert seen == ["http://labape-mailpit:8025/mail/api/v1/info"]
        assert (s["reachable"], s["version"], s["messages"], s["unread"]) == (True, "v1.31.5", 7, 2)
        assert s["applied"] is False and s["email_uses_mailpit"] is True
        (mailpit / "applied").write_text(stack_mail.wanted_revision())
        assert stack_mail.status(db)["applied"] is True
        monkeypatch.setattr(stack_mail.httpx, "get", lambda url, timeout: (_ for _ in ()).throw(httpx.ConnectError("refused")))
        down = stack_mail.status(db)
        assert down["reachable"] is False and "refused" in down["error"]


def _as(client, username, *roles):
    client.app.dependency_overrides[current_principal] = lambda: Principal(
        user_id=99, username=username, display_name="", roles=set(roles))


def test_the_api(client, mailpit, monkeypatch):
    _admin_session(client)
    assert client.get("/api/mail/auth").status_code == 200
    # Forwarding needs a server, and a user name needs its password.
    base = client.get("/api/admin/settings").json()["stack_mail"]
    assert base["relay"] is False and base["has_password"] is False and "password" not in base
    assert client.put("/api/admin/settings/stack_mail", json={**base, "relay": True}).status_code == 422
    r = client.put("/api/admin/settings/stack_mail", json={**base, "relay": True, "host": "smtp.example.com", "username": "lab"})
    assert r.status_code == 422 and "password" in r.text
    assert client.put("/api/admin/settings/stack_mail", json={**base, "allow": ["not-an-address"]}).status_code == 422
    r = client.put("/api/admin/settings/stack_mail", json={**base, "relay": True, "host": "smtp.example.com", "username": "lab",
                                                           "password": PW, "allow": ["@Example.org", "ops@example.com"]})
    assert r.status_code == 200, r.text
    assert r.json()["has_password"] is True and "password" not in r.json() and r.json()["allow"] == ["@example.org", "ops@example.com"]
    assert f"password: {PW}" in (mailpit / "relay.yaml").read_text()                          # applied at once
    with session_factory()() as db:
        assert get_secret(db, stack_mail.PASSWORD_SECRET) == PW
    # The test email goes the way LABaPe's own do, through Settings -> Email.
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda cfg, password, to, subject, body: sent.append((cfg.host, to, subject)))
    assert client.post("/api/admin/mail/test", json={"to": "x@example.com"}).status_code == 422          # Email isn't set up yet
    assert client.post("/api/admin/mail/use-for-email").status_code == 200
    r = client.post("/api/admin/mail/test", json={"to": "x@example.com"})
    assert r.status_code == 200 and sent == [("labape-mailpit", ["x@example.com"], "LABaPe test email")] and "Mailpit" in r.json()["message"]
    monkeypatch.setattr(stack_mail.httpx, "get", lambda url, timeout: httpx.Response(
        200, json={"Version": "v1", "Messages": 1}, request=httpx.Request("GET", url)))
    assert client.get("/api/admin/mail").json()["email_uses_mailpit"] is True
    # Only admins: not the Mail API, and not Mailpit's web page (Caddy asks /api/mail/auth first).
    _as(client, "dev", "deployer")
    assert client.get("/api/mail/auth").status_code == 403 and client.get("/api/admin/mail").status_code == 403
    client.app.dependency_overrides.clear()


def test_the_stack_files():
    compose = (ROOT / "container" / "compose.yaml").read_text(encoding="utf-8")
    assert "image: docker.io/axllent/mailpit:v" in compose and "profiles" not in compose.split("labape-mailpit:")[1].split("\n  labape-ca:")[0]
    for needle in ("LABAPE_MAIL_HOST: labape-mailpit", "LABAPE_MAILPIT_CONFIG: /var/lib/labape-mailpit",
                   "labape-mailpit-config:/var/lib/labape-mailpit", "labape-mailpit-config:/config",
                   "./mailpit/supervise.sh:/usr/local/bin/labape-mailpit.sh:ro", "MP_WEBROOT: /mail"):
        assert needle in compose, needle
    mailpit_block = compose.split("labape-mailpit:\n")[1].split("\n  labape-ca:")[0]
    assert '"${LABAPE_MAIL_BIND:-127.0.0.1}:1025:1025"' in mailpit_block                        # SMTP for the hosts' own mail
    assert "8025:" not in mailpit_block.split("healthcheck")[0].split("ports:")[1]              # the web page stays inside the stack
    for name in ("Caddyfile", "Caddyfile.labape-ca", "Caddyfile.names"):
        text = (ROOT / "container" / "caddy" / name).read_text(encoding="utf-8")
        assert "forward_auth labape-api:8000" in text and "uri /api/mail/auth" in text and "reverse_proxy labape-mailpit:8025" in text
        assert text.index("handle /mail/*") < text.index("reverse_proxy labape-api:8000")       # before the catch-all


@pytest.mark.skipif(os.name == "nt" or not shutil.which("sh"), reason="a POSIX shell script")
def test_the_supervisor_restarts_mailpit_when_the_options_change(tmp_path):
    conf = tmp_path / "conf"
    conf.mkdir()
    fake = tmp_path / "mailpit"
    fake.write_text('#!/bin/sh\necho "start ${MP_SMTP_RELAY_MATCHING:-none} ${MP_MAX_AGE:-} ${BOGUS:-}" >> "$LOG"\nexec sleep 300\n')
    fake.chmod(0o755)
    log = tmp_path / "log"
    (conf / "mailpit.env").write_text("LABAPE_REV=aaa\nMP_MAX_AGE=30d\nBOGUS=1\nMP_SMTP_RELAY_MATCHING=(?i)(x@y\\.z)\n")
    env = {**os.environ, "LABAPE_MAILPIT_CONF": str(conf), "LABAPE_MAILPIT_BIN": str(fake), "LOG": str(log)}
    proc = subprocess.Popen(["sh", str(ROOT / "container" / "mailpit" / "supervise.sh")], env=env)
    try:
        def wait(cond, seconds=15):
            end = time.time() + seconds
            while time.time() < end:
                if cond():
                    return True
                time.sleep(0.3)
            return False
        assert wait(lambda: (conf / "applied").exists() and (conf / "applied").read_text().strip() == "aaa")
        assert log.read_text().splitlines() == ["start (?i)(x@y\\.z) 30d "]                    # only the known keys, as text
        (conf / "mailpit.env").write_text("LABAPE_REV=bbb\nMP_MAX_AGE=7d\n")
        assert wait(lambda: (conf / "applied").read_text().strip() == "bbb", 20)
        assert log.read_text().splitlines()[-1] == "start none 7d "
    finally:
        proc.terminate()
        proc.wait(timeout=15)


# --- Planning_User-Email U1 and U2 ---

def test_forwarded_users_join_the_relay_list():
    env, _ = stack_mail.render(_cfg(relay=True, host="mx.example.com", allow=["@corp.example"]), "", ["adm.jesse@jlm.abq"])
    assert r"adm\.jesse@jlm\.abq" in env and "corp" in env
    env, _ = stack_mail.render(_cfg(relay=True, host="mx.example.com"), "", ["a@b.example"])
    assert "MP_SMTP_RELAY_MATCHING" in env
    env, _ = stack_mail.render(_cfg(relay=True, host="mx.example.com"), "", [])
    assert "MP_SMTP_RELAY_MATCHING" not in env


def test_admin_sets_an_address_that_sign_in_keeps(client):
    _admin_session(client)
    from labape.db import session_factory
    from labape.models import User
    with session_factory()() as db:
        appsettings.put(db, "stack_mail", appsettings.StackMailSettings(internal_domain="Jlm.abq."))
        u = User(provider="oidc", subject="s1", username="adm.jesse", groups=[])
        db.add(u)
        db.commit()
        uid = u.id
        assert appsettings.get(db, "stack_mail").internal_domain == "jlm.abq"
        assert stack_mail.default_address(db, "adm.jesse") == "adm.jesse@jlm.abq"
        assert stack_mail.default_address(db, "bad name") == ""
    r = client.put(f"/api/admin/users/{uid}/mail", json={"forward_mail": True})
    assert r.status_code == 409                      # no address yet
    assert client.put(f"/api/admin/users/{uid}/mail", json={"email": "nope"}).status_code == 422
    r = client.put(f"/api/admin/users/{uid}/mail", json={"email": "Jesse@Example.com", "forward_mail": True})
    assert r.status_code == 200 and r.json()["forward_mail"] is True
    with session_factory()() as db:
        assert stack_mail.forwarded_addresses(db) == ["jesse@example.com"]
        assert db.get(User, uid).email_locked
    r = client.put(f"/api/admin/users/{uid}/mail", json={"email": "", "forward_mail": False})
    with session_factory()() as db:
        u = db.get(User, uid)
        assert not u.email_locked and u.email == "adm.jesse@jlm.abq" and stack_mail.forwarded_addresses(db) == []


# --- U3: copies to an outside address, and Authentik's address ---

def _mailpit_fake(monkeypatch, messages, raws):
    import httpx
    sent, tagged = [], []

    def get(url, **kw):
        req = httpx.Request("GET", url)
        if url.endswith("/api/v1/messages"):
            return httpx.Response(200, json={"messages": messages}, request=req)
        mid = url.split("/message/")[1].split("/")[0]
        return httpx.Response(200, content=raws[mid], request=req)

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "put", lambda url, json=None, **kw: tagged.append(json) or httpx.Response(200, request=httpx.Request("PUT", url)))
    from labape import mailforward
    monkeypatch.setattr(mailforward, "_send", lambda cfg, pw, raw, to, timeout=20: sent.append((to, raw)))
    return sent, tagged


def test_mail_for_a_forwarded_user_is_copied_once_and_only_new_mail(client, mailpit, monkeypatch):
    import datetime as dt
    from labape import mailforward
    from labape.models import User
    _admin_session(client)
    with session_factory()() as db:
        appsettings.put(db, "smtp", appsettings.SmtpSettings(enabled=True, host="labape-mailpit", port=1025, security="none",
                                                              from_address="labape@lab.example.test"))
        u = User(provider="oidc", subject="s2", username="ann", email="ann@jlm.abq", groups=[])
        db.add(u)
        db.commit()
        uid = u.id
    assert client.put(f"/api/admin/users/{uid}/mail", json={"forward_to": "ann@home.example"}).status_code == 200
    assert client.put(f"/api/admin/users/{uid}/mail", json={"forward_to": "bad"}).status_code == 422
    now = dt.datetime.now(dt.timezone.utc)
    old = (now - dt.timedelta(days=1)).isoformat()
    msgs = [{"ID": "new", "To": [{"Address": "Ann@jlm.abq"}], "Created": now.isoformat(), "Tags": [], "Subject": "hi"},
            {"ID": "old", "To": [{"Address": "ann@jlm.abq"}], "Created": old, "Tags": []},
            {"ID": "done", "To": [{"Address": "ann@jlm.abq"}], "Created": now.isoformat(), "Tags": ["forwarded"]},
            {"ID": "other", "To": [{"Address": "bob@jlm.abq"}], "Created": now.isoformat(), "Tags": []}]
    sent, tagged = _mailpit_fake(monkeypatch, msgs, {"new": b"Subject: hi\r\n\r\nbody\r\n"})
    with session_factory()() as db:
        assert "ann@home.example" in stack_mail.forwarded_addresses(db)         # Mailpit relays the copy
        assert mailforward.run(db) == 1
    assert [s[0] for s in sent] == ["ann@home.example"] and tagged == [{"IDs": ["new"], "Tags": ["forwarded"]}]
    assert client.put(f"/api/admin/users/{uid}/mail", json={"forward_to": ""}).status_code == 200
    with session_factory()() as db:
        assert mailforward.run(db) == 0


def test_a_failed_copy_is_tried_again(client, mailpit, monkeypatch):
    import datetime as dt
    from labape import mailforward
    from labape.models import User
    with session_factory()() as db:
        appsettings.put(db, "smtp", appsettings.SmtpSettings(enabled=True, host="h", port=25, security="none", from_address="a@b.example"))
        db.add(User(provider="oidc", subject="s3", username="cy", email="cy@jlm.abq", forward_to="cy@x.example", groups=[],
                    forward_since=dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)))
        db.commit()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    sent, tagged = _mailpit_fake(monkeypatch, [{"ID": "m", "To": [{"Address": "cy@jlm.abq"}], "Created": now, "Tags": []}], {"m": b"x"})
    import smtplib
    monkeypatch.setattr(mailforward, "_send", lambda *a, **k: (_ for _ in ()).throw(smtplib.SMTPException("down")))
    with session_factory()() as db:
        assert mailforward.run(db) == 0
    assert tagged == []                                  # not tagged: the next minute tries again


def test_authentik_gets_the_address(client, monkeypatch):
    import httpx
    from labape import authentik_mail
    from labape.models import User
    from labape.security import put_secret
    calls = []
    with session_factory()() as db:
        u = User(provider="oidc", subject="s4", username="dee", email="dee@jlm.abq", groups=[])
        db.add(u)
        db.commit()
        assert "Authentik" in authentik_mail.sync(db, u) or "Directory" in authentik_mail.sync(db, u)     # not set up: says why
        appsettings.put(db, "directory", appsettings.DirectorySettings(enabled=True, api_url="https://ak.example.test"))
        put_secret(db, authentik_mail.ELEVATED_SECRET, "tok")
        monkeypatch.setattr(httpx, "get", lambda url, **kw: httpx.Response(200, json={"results": [{"username": "dee", "pk": 7, "email": ""}]},
                                                                           request=httpx.Request("GET", url)))
        monkeypatch.setattr(httpx, "patch", lambda url, json=None, **kw: calls.append((url, json)) or httpx.Response(200, request=httpx.Request("PATCH", url)))
        assert authentik_mail.sync(db, u) == ""
    assert calls == [("https://ak.example.test/api/v3/core/users/7/", {"email": "dee@jlm.abq"})]


class _FakeAdmin:
    """A stand-in for akadmin's client: records posts, answers the lookups grant_user makes."""
    def __init__(self, superuser=False, known=True):
        self.superuser, self.known, self.posts = superuser, known, []

    def get(self, url, params=None, **kw):
        req = httpx.Request("GET", url)
        if "/core/users/" in url:
            res = [{"username": params["username"], "pk": 41, "is_superuser": self.superuser}] if self.known else []
            return httpx.Response(200, json={"results": res}, request=req)
        return httpx.Response(200, json={"results": [{"name": "labape-mail-sync", "pk": "role-1"}]}, request=req)

    def post(self, url, json=None, **kw):
        self.posts.append((url, json))
        return httpx.Response(200, request=httpx.Request("POST", url))


def _fake_akadmin(monkeypatch, fake):
    import contextlib
    from labape import authentik_admin as aa, elevated
    from labape.security import put_secret
    with session_factory()() as db:
        appsettings.put(db, "directory", appsettings.DirectorySettings(enabled=True, api_url="https://ak.example.test"))
        put_secret(db, aa.SECRET, "pw")
    monkeypatch.setattr(aa, "admin_client", lambda *a, **k: contextlib.nullcontext(fake))
    return elevated


def test_grant_gives_the_account_one_user(client, monkeypatch):
    fake = _FakeAdmin()
    elevated = _fake_akadmin(monkeypatch, fake)
    with session_factory()() as db:
        assert elevated.grant_user(db, "dee") == ""
    url, body = fake.posts[0]
    assert url.endswith("/rbac/permissions/assigned_by_roles/role-1/assign/")
    assert body == {"permissions": ["authentik_core.view_user", "authentik_core.change_user"],
                    "model": "authentik_core.user", "object_pk": "41"}


def test_grant_never_gives_an_administrator(client, monkeypatch):
    fake = _FakeAdmin(superuser=True)
    elevated = _fake_akadmin(monkeypatch, fake)
    with session_factory()() as db:
        assert "administrator" in elevated.grant_user(db, "boss")
    assert fake.posts == []


def test_sync_grants_then_writes(client, monkeypatch):
    from labape import authentik_mail, elevated
    from labape.models import User
    from labape.security import put_secret
    seen, calls = [], []
    with session_factory()() as db:
        u = User(provider="oidc", subject="s9", username="eve", email="eve@jlm.lan", groups=[])
        db.add(u)
        db.commit()
        appsettings.put(db, "directory", appsettings.DirectorySettings(enabled=True, api_url="https://ak.example.test"))
        put_secret(db, authentik_mail.ELEVATED_SECRET, "tok")
        answers = [[], [{"username": "eve", "pk": 9, "email": ""}]]      # not visible yet, visible once granted
        monkeypatch.setattr(httpx, "get", lambda url, **kw: httpx.Response(200, json={"results": answers.pop(0)},
                                                                           request=httpx.Request("GET", url)))
        monkeypatch.setattr(elevated, "grant_user", lambda db, name: seen.append(name) or "")
        monkeypatch.setattr(httpx, "patch", lambda url, json=None, **kw: calls.append((url, json)) or httpx.Response(200, request=httpx.Request("PATCH", url)))
        assert authentik_mail.sync(db, u) == ""
        assert seen == ["eve"] and calls == [("https://ak.example.test/api/v3/core/users/9/", {"email": "eve@jlm.lan"})]
        monkeypatch.setattr(elevated, "grant_user", lambda db, name: "eve is an Authentik administrator")
        monkeypatch.setattr(httpx, "get", lambda url, **kw: httpx.Response(200, json={"results": []}, request=httpx.Request("GET", url)))
        assert "administrator" in authentik_mail.sync(db, u)


def test_sync_treats_a_403_listing_as_not_granted_yet(client, monkeypatch):
    from labape import authentik_mail, elevated
    from labape.models import User
    from labape.security import put_secret
    seen = []
    with session_factory()() as db:
        u = User(provider="oidc", subject="s10", username="fay", email="fay@jlm.lan", groups=[])
        db.add(u)
        db.commit()
        appsettings.put(db, "directory", appsettings.DirectorySettings(enabled=True, api_url="https://ak.example.test"))
        put_secret(db, authentik_mail.ELEVATED_SECRET, "tok")
        answers = [httpx.Response(403, json={}), httpx.Response(200, json={"results": [{"username": "fay", "pk": 3, "email": ""}]})]
        monkeypatch.setattr(httpx, "get", lambda url, **kw: (lambda r: (setattr(r, "_request", httpx.Request("GET", url)), r)[1])(answers.pop(0)))
        monkeypatch.setattr(elevated, "grant_user", lambda db, name: seen.append(name) or "")
        monkeypatch.setattr(httpx, "patch", lambda url, json=None, **kw: httpx.Response(200, request=httpx.Request("PATCH", url)))
        assert authentik_mail.sync(db, u) == "" and seen == ["fay"]

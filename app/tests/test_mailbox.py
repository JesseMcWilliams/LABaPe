"""The mailbox server (design §95, Planning_Mail-Server): set-up, accounts, forwards, catch-all, app passwords."""
import datetime as dt

import pytest
from sqlalchemy import select

from labape import appsettings, mailbox, mailforward, update
from labape.config import get_settings
from labape.db import session_factory
from labape.models import User

from test_api import _admin_session


REAL_JMAP = mailbox.Jmap


class FakeStalwart:
    """Enough of Stalwart's JMAP management API for LABaPe's calls; one instance shared by every Jmap()."""

    def __init__(self):
        self.domains = {"b": {"name": "labape.test", "catchAllAddress": None}}
        self.accounts = {}                    # id -> {name, description, @type}
        self.scripts = {}                     # account id -> {id: {name, isActive, contents}} (JMAP SieveScript)
        self.blobs = {}
        self.script_sets = 0
        self.apps = {}                        # account id -> {id: {...}}
        self.certs = {}
        self.spam = {"singleton": {"enable": True}}
        self.routes = {}
        self.strategy = {"singleton": {}}
        self.reloaded = 0
        self.bootstrapped = None
        self.n = 0

    def _id(self):
        self.n += 1
        return f"i{self.n}"

    def factory(self, user, password, base=None, timeout=20):
        fake = self

        class J(REAL_JMAP):
            def __init__(self):
                self.user, self.password = user, password

            def account(self):
                return "sys"

            def call(self, method, args, account=None):
                return fake.handle(self.user, self.password, method, args, account)

            def upload(self, account, data, kind="application/sieve"):
                fake.n += 1
                fake.blobs[f"blob{fake.n}"] = data.decode()
                return f"blob{fake.n}"
        return J()

    def handle(self, user, password, method, args, account):
        obj, _, op = method.rpartition("/")
        if method == "x:Bootstrap/set":
            if (user, password) != ("admin", "recover"):
                raise mailbox.MailboxError("refused")
            self.bootstrapped = args["update"]["singleton"]
            return {"updated": {"singleton": {"username": "admin@labape.test", "secret": "perm-secret"}}}
        if user != "admin@labape.test" or password != "perm-secret":
            raise mailbox.MailboxError("the mail server refused LABaPe's administrator login")
        store = {"x:Domain": self.domains, "x:Account": self.accounts, "x:Certificate": self.certs,
                 "x:MtaRoute": self.routes, "x:MtaOutboundStrategy": self.strategy}.get(obj)
        if obj == "x:Action":
            self.reloaded += 1
            store = {}
        if obj == "x:SpamSettings":
            store = self.spam
        if obj == "x:AppPassword":
            store = self.apps.setdefault(account, {})
        if method == "SieveScript/get":
            return {"list": [{**v, "id": k} for k, v in self.scripts.setdefault(account, {}).items()]}
        if method == "SieveScript/set":
            mine, out = self.scripts.setdefault(account, {}), {}
            self.script_sets += 1
            for key, val in (args.get("create") or {}).items():
                nid = self._id()
                mine[nid] = {"name": val["name"], "contents": self.blobs[val["blobId"]], "isActive": False}
                out.setdefault("created", {})[key] = {"id": nid}
                if args.get("onSuccessActivateScript") == "#" + key:
                    for other in mine.values():
                        other["isActive"] = False
                    mine[nid]["isActive"] = True
            for key in args.get("destroy") or []:         # as the real server: destroys first, so an active script refuses
                if mine.get(key, {}).get("isActive"):
                    out.setdefault("notDestroyed", {})[key] = {"type": "sieveIsActive"}
                else:
                    mine.pop(key, None)
            if args.get("onSuccessDeactivateScript") and not out.get("notDestroyed"):
                for other in mine.values():
                    other["isActive"] = False
            return out
        if op == "query":
            return {"ids": list(store)}
        if op == "get":
            ids = args.get("ids")
            return {"list": [{**v, "id": k} for k, v in store.items() if ids is None or k in ids]}
        out = {"created": {}}
        for key, val in (args.get("create") or {}).items():
            nid = self._id()
            val = dict(val)
            if obj == "x:AppPassword":
                val["secret"] = "app_generated"
                out["created"][key] = {"id": nid, "secret": "app_generated"}
            else:
                out["created"][key] = {"id": nid}
            store[nid] = val
        for key, val in (args.get("update") or {}).items():
            store[key].update(val)
        for key in args.get("destroy") or []:
            store.pop(key, None)
        return out


@pytest.fixture()
def stalwart(monkeypatch, tmp_path, db_reset):
    fake = FakeStalwart()
    monkeypatch.setattr(mailbox, "Jmap", fake.factory)
    monkeypatch.setenv("LABAPE_MAILBOX_URL", "http://labape-mailbox:8080")
    monkeypatch.setattr(get_settings(), "update_dir", tmp_path)
    monkeypatch.setattr(update, "agent_installed", lambda: True)
    monkeypatch.setattr(update, "busy", lambda: False)
    sent = []
    monkeypatch.setattr(update, "write_request", lambda a, t, actor, **kw: sent.append((a, t, kw)) or {"id": "r1"})
    from labape import ca
    monkeypatch.setattr(ca, "configured", lambda: False)
    with session_factory()() as db:
        s = appsettings.get(db, "stack_mail").model_copy(update={"internal_domain": "labape.test"})
        appsettings.put(db, "stack_mail", s)
    fake.sent, fake.dir = sent, tmp_path
    return fake


def _first(db, stalwart):
    """enable, bootstrap, and the restart the server needs afterwards; leaves the first real pass done."""
    mailbox.enable(db, "root")
    (stalwart.dir / "mailbox" / "recovery.env").write_text("STALWART_RECOVERY_ADMIN=admin:recover\n")
    first = mailbox.sync(db)
    assert first == {"ok": False, "error": "restarting"} and stalwart.sent[-1][:2] == ("mailbox", "restart")
    return mailbox.sync(db)


def _users(db):
    db.add_all([User(provider="t", subject="1", username="alice", email="Alice@labape.test", display_name="Alice"),
                User(provider="t", subject="2", username="bob", email="bob@labape.test", forward_to="bob@example.org"),
                User(provider="t", subject="3", username="carol", email="carol@elsewhere.test"),
                User(provider="t", subject="4", username="dave", email="dave@labape.test", disabled_at=dt.datetime.now(dt.timezone.utc))])
    db.commit()


def test_enable_writes_the_recovery_password_and_asks_the_agent(stalwart):
    with session_factory()() as db:
        mailbox.enable(db, "root", bind="172.21.20.11")
        c = mailbox.config(db)
    assert c["enabled"] and c["hostname"] == "mail.labape.test"
    assert stalwart.sent == [("mailbox", "enable", {"hostname": "mail.labape.test", "address": "172.21.20.11"})]
    text = (stalwart.dir / "mailbox" / "recovery.env").read_text()
    assert text.startswith("STALWART_RECOVERY_ADMIN=admin:") and (oct((stalwart.dir / "mailbox" / "recovery.env").stat().st_mode)[-3:] in ("600", "666", "644"))


def test_enable_needs_a_domain_and_a_valid_name(stalwart):
    with session_factory()() as db:
        appsettings.put(db, "stack_mail", appsettings.get(db, "stack_mail").model_copy(update={"internal_domain": ""}))
        with pytest.raises(mailbox.MailboxError, match="internal email domain"):
            mailbox.enable(db, "root")
        appsettings.put(db, "stack_mail", appsettings.get(db, "stack_mail").model_copy(update={"internal_domain": "labape.test"}))
        with pytest.raises(mailbox.MailboxError, match="host name"):
            mailbox.enable(db, "root", hostname="not a host")
        with pytest.raises(mailbox.MailboxError, match="IPv4"):
            mailbox.enable(db, "root", bind="mailhost")


def test_first_sync_bootstraps_keeps_the_secret_and_makes_accounts(stalwart):
    with session_factory()() as db:
        _users(db)
        out = _first(db, stalwart)
        assert out["ok"], out
        assert stalwart.bootstrapped["defaultDomain"] == "labape.test" and stalwart.bootstrapped["requestTlsCertificate"] is False
        assert mailbox.config(db)["bootstrapped"] is True
        assert not (stalwart.dir / "mailbox" / "recovery.env").exists()       # the one-off password is gone
        names = sorted(a["name"] for a in stalwart.accounts.values())
        assert names == ["alice", "bob", "dave", "postmaster"]                 # carol's address is outside the domain
        assert stalwart.domains["b"]["catchAllAddress"] == "postmaster@labape.test"
        # a second pass changes nothing
        assert mailbox.sync(db)["created"] == 0
        assert stalwart.spam["singleton"]["enable"] is False and stalwart.reloaded == 1     # once, not every pass


def test_forward_scripts_follow_the_forward_to_address(stalwart):
    with session_factory()() as db:
        _users(db)
        _first(db, stalwart)
        bob = next(i for i, a in stalwart.accounts.items() if a["name"] == "bob")
        script = next(iter(stalwart.scripts[bob].values()))
        assert 'redirect :copy "bob@example.org"' in script["contents"] and script["isActive"]
        assert script["name"].startswith("labape-forward-")
        assert mailforward.targets(db) and mailbox.handles_forward(db)         # Mailpit's copier steps aside
        u = db.query(User).filter_by(username="bob").one()
        u.forward_to = ""
        db.commit()
        mailbox.sync(db)
        assert stalwart.scripts[bob] == {}


def test_catch_all_can_be_switched_off(stalwart):
    with session_factory()() as db:
        _first(db, stalwart)
        mailbox.save(db, {**mailbox.config(db), "catch_all": False})
        mailbox.sync(db)
        assert stalwart.domains["b"]["catchAllAddress"] is None


def test_app_password_is_server_made_and_a_disabled_user_loses_theirs(stalwart):
    with session_factory()() as db:
        _users(db)
        _first(db, stalwart)
        alice = db.query(User).filter_by(username="alice").one()
        got = mailbox.create_app_password(db, alice)
        assert got == {"username": "alice@labape.test", "password": "app_generated", "host": "mail.labape.test"}
        carol = db.query(User).filter_by(username="carol").one()
        with pytest.raises(mailbox.MailboxError, match="no mailbox"):
            mailbox.create_app_password(db, carol)
        dave = db.query(User).filter_by(username="dave").one()
        with pytest.raises(mailbox.MailboxError, match="disabled"):
            mailbox.create_app_password(db, dave)
        acct = next(i for i, a in stalwart.accounts.items() if a["name"] == "dave")
        stalwart.apps[acct] = {"p1": {"description": "old"}}
        mailbox.sync(db)
        assert stalwart.apps[acct] == {}


def test_a_failure_is_kept_for_the_page(stalwart):
    with session_factory()() as db:
        mailbox.enable(db, "root")
        (stalwart.dir / "mailbox" / "recovery.env").unlink()
        out = mailbox.sync(db)                                                  # no recovery file, never bootstrapped
        assert out["ok"] is False
        s = mailbox.status(db)
        assert s["enabled"] and not s["ok"] and "recovery" in s["error"]


def test_the_api(client, stalwart):
    _admin_session(client)
    assert client.get("/api/admin/mailbox").json()["enabled"] is False
    assert client.get("/api/mailbox/info").json() == {"enabled": False}
    r = client.post("/api/admin/mailbox/enable", json={"hostname": "mail.labape.test", "bind": "172.21.20.11"})
    assert r.status_code == 200 and r.json()["queued"] and r.json()["enabled"]
    assert client.post("/api/admin/mailbox/enable", json={"hostname": "bad host"}).status_code == 422
    assert client.put("/api/admin/mailbox/catch-all", json={"catch_all": False}).json()["catch_all"] is False
    assert client.post("/api/admin/mailbox/disable").json()["enabled"] is False
    assert client.post("/api/admin/mailbox/sync").status_code == 409


def test_not_available_without_the_compose_service(client, monkeypatch, db_reset):
    monkeypatch.delenv("LABAPE_MAILBOX_URL", raising=False)
    _admin_session(client)
    assert client.get("/api/admin/mailbox").json()["available"] is False
    assert client.post("/api/admin/mailbox/enable", json={}).status_code == 409


def test_outside_mail_goes_through_the_email_settings(stalwart):
    from labape import appsettings
    from labape.security import put_secret
    with session_factory()() as db:
        _first(db, stalwart)
        assert stalwart.routes == {} and stalwart.strategy["singleton"] == {}        # no Email settings: nothing changed
        appsettings.put(db, "smtp", appsettings.SmtpSettings(enabled=True, host="smtp.example.test", port=587,
                                                             security="starttls", username="u", from_address="a@b.example"))
        put_secret(db, appsettings.SMTP_PASSWORD_SECRET, "pw")
        assert mailbox.sync(db)["ok"]
        (route,) = stalwart.routes.values()
        assert route["host"] == "smtp.example.test" and route["port"] == 587 and route["implicitTls"] is False
        assert route["auth"] == {"@type": "Basic", "username": "u", "secret": {"@type": "Value", "secret": "pw"}}
        assert stalwart.strategy["singleton"]["route"]["else"] == "'labape-relay'"
        reloads = stalwart.reloaded
        assert mailbox.sync(db)["ok"] and stalwart.reloaded == reloads               # unchanged: not rewritten
        put_secret(db, appsettings.SMTP_PASSWORD_SECRET, "pw2")                      # a new password is carried over
        assert mailbox.sync(db)["ok"]
        (route,) = stalwart.routes.values()
        assert route["auth"]["secret"]["secret"] == "pw2" and len(stalwart.routes) == 1
        appsettings.put(db, "smtp", appsettings.SmtpSettings(enabled=False))          # off again: back to direct delivery
        assert mailbox.sync(db)["ok"]
        assert stalwart.routes == {} and stalwart.strategy["singleton"]["route"]["else"] == "'mx'"


def test_a_forward_is_written_once_and_replaced_when_the_address_changes(stalwart):
    with session_factory()() as db:
        _first(db, stalwart)
        _users(db)
        assert mailbox.sync(db)["ok"]
        bob = next(a for a, v in stalwart.scripts.items() if v)
        sets = stalwart.script_sets
        assert mailbox.sync(db)["ok"] and mailbox.sync(db)["ok"]
        assert stalwart.script_sets == sets                               # unchanged: not written again
        user = db.scalar(select(User).where(User.username == "bob"))
        user.forward_to = "bob@elsewhere.example"
        db.commit()
        assert mailbox.sync(db)["ok"]
        (script,) = stalwart.scripts[bob].values()                        # the old one is gone, one active script remains
        assert "bob@elsewhere.example" in script["contents"] and script["isActive"]
        user.forward_to = ""
        db.commit()
        assert mailbox.sync(db)["ok"] and stalwart.scripts[bob] == {}


def test_own_mail_goes_through_the_mailbox_server(stalwart, client):
    from labape import appsettings
    from labape.security import get_secret
    with session_factory()() as db:
        _first(db, stalwart)
        appsettings.put(db, "smtp", appsettings.SmtpSettings(enabled=True, host="smtp.example.test", port=587, from_address="a@b.example"))
        cfg, pw = mailbox.smtp_for(db)
        assert cfg.host == "smtp.example.test"                                       # switch off: Settings -> Email
        mailbox.save(db, {**mailbox.config(db), "own_mail": True})
        assert mailbox.smtp_for(db)[0].host == "smtp.example.test"                   # on, but no login made yet: unchanged
        assert mailbox.sync(db)["ok"]
        assert get_secret(db, mailbox.OWN_SECRET) == "app_generated"
        assert any(a["name"] == "labape" for a in stalwart.accounts.values())
        cfg, pw = mailbox.smtp_for(db)
        assert (cfg.host, cfg.port, cfg.security, cfg.username, pw) == ("labape-mailbox", 465, "ssl", "labape@labape.test", "app_generated")
        assert cfg.from_address == "labape@labape.test"                              # the account's own sender
        appsettings.put(db, "smtp", appsettings.SmtpSettings(enabled=False))        # outside server off: still sends internally
        cfg, _ = mailbox.smtp_for(db)
        assert cfg.enabled and cfg.from_address == "labape@labape.test"
        own = next(i for i, a in stalwart.accounts.items() if a["name"] == "labape")
        assert mailbox.sync(db)["ok"] and mailbox.sync(db)["ok"] and len(stalwart.apps[own]) == 1       # one login, not one per pass


def test_own_mail_needs_the_server_and_has_an_api(client, stalwart):
    _admin_session(client)
    assert client.put("/api/admin/mailbox/own-mail", json={"own_mail": True}).status_code == 409


def test_backup_and_restore_carry_the_mailbox_volumes():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    backup = (root / "deploy" / "stack-backup.sh").read_text(encoding="utf-8")
    restore = (root / "deploy" / "stack-restore.sh").read_text(encoding="utf-8")
    assert "labape-mailbox-data labape-mailbox-etc" in backup
    # the profile service isn't started by a plain `up -d`: the restore starts it when the backup held its mail
    assert "--profile mailbox up -d labape-mailbox" in restore and "labape-mailbox-data.tgz" in restore


def test_a_changed_address_renames_the_mailbox(stalwart):
    with session_factory()() as db:
        _users(db)
        _first(db, stalwart)
        alice_id = next(i for i, a in stalwart.accounts.items() if a["name"] == "alice")
        u = db.scalars(select(User).where(User.username == "alice")).one()
        u.email = "alicia@labape.test"
        db.commit()
        out = mailbox.sync(db)
        assert out["renamed"] == 1 and out["created"] == 0, out
        assert stalwart.accounts[alice_id]["name"] == "alicia"             # the same account, with its mail
        assert sorted(a["name"] for a in stalwart.accounts.values()) == ["alicia", "bob", "dave", "postmaster"]


def test_a_refused_rename_makes_a_new_account_and_keeps_the_old(stalwart, monkeypatch):
    with session_factory()() as db:
        _users(db)
        _first(db, stalwart)
        u = db.scalars(select(User).where(User.username == "alice")).one()
        u.email = "alicia@labape.test"
        db.commit()
        real = stalwart.handle

        def refuse(user, password, method, args, account):
            if method == "x:Account/set" and any("name" in v for v in (args.get("update") or {}).values()):
                return {"notUpdated": {k: {"type": "forbidden"} for k in args["update"]}}
            return real(user, password, method, args, account)
        monkeypatch.setattr(stalwart, "handle", refuse)
        out = mailbox.sync(db)
        assert out["ok"] and out["renamed"] == 0 and out["created"] == 1, out
        assert sorted(a["name"] for a in stalwart.accounts.values()) == ["alice", "alicia", "bob", "dave", "postmaster"]


def test_info_gives_the_users_own_address(client, stalwart):
    _admin_session(client)
    with session_factory()() as db:
        _users(db)
        mailbox.enable(db, "root")
        mailbox.save(db, {**mailbox.config(db), "bootstrapped": True})
        me = client.get("/api/auth/me").json()
        u = db.get(User, me["id"]) if "id" in me else None
        if u is None:
            u = db.scalars(select(User).where(User.username == me["username"])).one()
        u.email = "admin1@labape.test"
        db.commit()
    got = client.get("/api/mailbox/info").json()
    assert got["enabled"] and got["address"] == "admin1@labape.test" and got["imaps"] == 993


def test_cli_mailbox_enable_sets_the_domain_and_asks_the_agent(stalwart, capsys):
    import argparse
    from labape import cli
    with session_factory()() as db:
        appsettings.put(db, "stack_mail", appsettings.get(db, "stack_mail").model_copy(update={"internal_domain": ""}))
    args = argparse.Namespace(domain="Lab.Test", hostname="mail.lab.test", bind="172.21.20.11", force=False)
    assert cli.cmd_mailbox_enable(args) == 0
    with session_factory()() as db:
        assert appsettings.get(db, "stack_mail").internal_domain == "lab.test"
        assert mailbox.config(db)["enabled"] and mailbox.config(db)["hostname"] == "mail.lab.test"
    assert stalwart.sent == [("mailbox", "enable", {"hostname": "mail.lab.test", "address": "172.21.20.11"})]
    # a different domain is refused without --force
    assert cli.cmd_mailbox_enable(argparse.Namespace(domain="other.test", hostname="", bind="", force=False)) == 1


def test_the_server_name_can_be_changed_and_the_old_certificate_goes(client, stalwart):
    _admin_session(client)
    with session_factory()() as db:
        assert client.put("/api/admin/mailbox/hostname", json={"hostname": "mail.other.test"}).status_code == 409    # not set up yet
        mailbox.enable(db, "root", hostname="mail.labape.test")
    assert client.put("/api/admin/mailbox/hostname", json={"hostname": "bad host"}).status_code == 422
    r = client.put("/api/admin/mailbox/hostname", json={"hostname": "Mail.Jlm.Lan"})
    assert r.status_code == 200 and r.json()["hostname"] == "mail.jlm.lan"
    stalwart.certs.update({"old": {"subjectAlternativeNames": ["mail.labape.test", "labape-mailbox", "localhost"]},
                           "new": {"subjectAlternativeNames": ["mail.jlm.lan", "labape-mailbox", "localhost"]},
                           "other": {"subjectAlternativeNames": ["something.else"]}})
    j = mailbox.Jmap("admin@labape.test", "perm-secret")
    mailbox._drop_stale_certificates(j, {"mail.jlm.lan", "labape-mailbox", "localhost"})
    assert sorted(stalwart.certs) == ["new", "other"]                  # only this server's own old certificate was removed


def test_a_changed_name_asks_the_agent_to_move_the_web_address(client, stalwart):
    _admin_session(client)
    with session_factory()() as db:
        mailbox.enable(db, "root", hostname="mail.labape.test")
    stalwart.sent.clear()
    assert client.put("/api/admin/mailbox/hostname", json={"hostname": "mail.jlm.lan"}).status_code == 200
    assert stalwart.sent == [("mailbox", "name", {"hostname": "mail.jlm.lan"})]


def test_app_passwords_can_be_listed_and_revoked(client, stalwart):
    _admin_session(client)
    with session_factory()() as db:
        _users(db)
        _first(db, stalwart)
        bob = db.scalars(select(User).where(User.username == "bob")).one()
        alice = db.scalars(select(User).where(User.username == "alice")).one()
        made = mailbox.create_app_password(db, bob, "phone")
        mailbox.create_app_password(db, bob, "laptop")
        mailbox.create_app_password(db, alice, "alice's")
        assert [p["description"] for p in mailbox.list_app_passwords(db, bob)["items"]] == ["phone", "laptop"]
        assert "password" in made and "secret" not in str(mailbox.list_app_passwords(db, bob))        # a secret is never listed again
        listing = client.get(f"/api/admin/mailbox/users/{bob.id}/app-passwords").json()
        assert listing["limit"] == 5 and len(listing["items"]) == 2
        alice_pw = mailbox.list_app_passwords(db, alice)["items"][0]["id"]
        # one user's id can't be used to remove another's
        assert client.delete(f"/api/admin/mailbox/users/{bob.id}/app-passwords/{alice_pw}").status_code == 404
        first = listing["items"][0]["id"]
        left = client.delete(f"/api/admin/mailbox/users/{bob.id}/app-passwords/{first}").json()
        assert [p["description"] for p in left["items"]] == ["laptop"]
        assert len(mailbox.list_app_passwords(db, alice)["items"]) == 1

"""Forgejo (design §86): its secrets in the platform store, the admin API, the agent's `forgejo` action, ctl.sh."""
from pathlib import Path

import pytest

from labape import forgejo, update
from labape.config import get_settings
from labape.db import session_factory
from labape.models import AuditLog

from test_api import _admin_session

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def agent(monkeypatch):
    sent = []
    monkeypatch.setattr(update, "agent_installed", lambda: True)
    monkeypatch.setattr(update, "busy", lambda: False)
    monkeypatch.setattr(update, "write_request", lambda action, target, actor, **kw: sent.append((action, target, actor)) or
                        {"id": f"r{len(sent)}"})
    monkeypatch.setattr(get_settings(), "forgejo_hostname", "Git.Lab.Test")
    monkeypatch.setattr(get_settings(), "forgejo_ssh_port", 2222)
    return sent


def test_secrets_are_made_once_and_kept(app):
    with session_factory()() as db:
        first = forgejo.get_or_create(db, "oidc_secret")
        assert len(first) >= 32 and forgejo.get_or_create(db, "oidc_secret") == first
        assert forgejo.get(db, "admin_password") is None
        forgejo.put(db, "admin_password", "ThisIsMy_FAKE_Password6!")
        assert forgejo.get(db, "admin_password") == "ThisIsMy_FAKE_Password6!"
        with pytest.raises(forgejo.ForgejoError):
            forgejo.get(db, "nope")


def test_status_reveal_reset_and_apply(client, agent):
    _admin_session(client)
    st = client.get("/api/admin/forgejo").json()
    assert st["installed"] and st["url"] == "https://git.lab.test/" and st["clone_ssh"] == "ssh://git@git.lab.test:2222/"
    assert st["oidc_secret_stored"] is False and st["admin_password_stored"] is False
    assert client.post("/api/admin/forgejo/break-glass/reveal").status_code == 404          # nothing stored yet
    with session_factory()() as db:
        forgejo.put(db, "admin_password", "ThisIsMy_FAKE_Password6!")
    r = client.post("/api/admin/forgejo/break-glass/reveal")
    assert r.status_code == 200 and r.json() == {"username": "labape-breakglass", "password": "ThisIsMy_FAKE_Password6!"}
    assert client.post("/api/admin/forgejo/break-glass/reset").json()["queued"] is True
    assert client.post("/api/admin/forgejo/oidc/apply").json()["queued"] is True
    assert [(a, t) for a, t, _ in agent] == [("forgejo", "reset-admin"), ("forgejo", "oidc")]
    with session_factory()() as db:
        actions = [a.action for a in db.query(AuditLog).order_by(AuditLog.id)]
    assert actions.count("forgejo.breakglass.reveal") == 2 and "forgejo.breakglass.reset" in actions and "forgejo.oidc.apply" in actions


def test_the_agent_must_be_there_and_free(client, monkeypatch):
    _admin_session(client)
    monkeypatch.setattr(update, "agent_installed", lambda: False)
    r = client.post("/api/admin/forgejo/oidc/apply")
    assert r.status_code == 409 and "ctl.sh oidc" in r.text
    monkeypatch.setattr(update, "agent_installed", lambda: True)
    monkeypatch.setattr(update, "busy", lambda: True)
    assert client.post("/api/admin/forgejo/break-glass/reset").status_code == 409


def test_only_admins_reach_it(client):
    assert client.get("/api/admin/forgejo").status_code in (401, 403)
    assert client.post("/api/admin/forgejo/break-glass/reveal").status_code in (401, 403)


def test_ctl_agent_and_installer_wiring():
    ctl = (ROOT / "container" / "forgejo" / "ctl.sh").read_bytes().decode()
    agent = (ROOT / "deploy" / "update-agent" / "labape-update.sh").read_bytes().decode()
    steps = (ROOT / "deploy" / "labape_deploy" / "steps_stack.py").read_text(encoding="utf-8")
    sso = (ROOT / "tools" / "authentik-test" / "sso.py").read_text(encoding="utf-8")
    assert "\r" not in ctl and "\r" not in agent
    # the secrets never ride on a host command line: by name (-e) or on stdin
    assert "-e FJ_SECRET" in ctl and "forgejo-secret get oidc_secret --create" in ctl and "store_put admin_password" in ctl
    assert '"$ACTION" = forgejo' in agent and "forgejo/ctl.sh" in agent and "oidc|reset-admin" in agent
    assert "ctl, \"admin-store\"" in steps and "ctl, \"oidc\"" in steps
    assert "SSO_ACCESS_GROUPS" in sso and "PolicyBinding" in sso
    cf = (ROOT / "container" / "compose.yaml").read_text(encoding="utf-8")
    assert "ALLOW_ONLY_EXTERNAL_REGISTRATION" in cf and "LABAPE_FORGEJO_PASSWORD_SIGNIN" in cf and "SSL_CERT_FILE" in cf
    assert "labape-forgejo" in steps and forgejo.ADMIN_GROUP in ctl and forgejo.USER_GROUP in ctl


def test_cli_get_and_put(app, capsys, monkeypatch):
    import io
    from types import SimpleNamespace
    from labape import cli
    assert cli.cmd_forgejo_secret(SimpleNamespace(action="get", name="oidc_secret", create=False)) == 3     # none yet
    capsys.readouterr()
    assert cli.cmd_forgejo_secret(SimpleNamespace(action="get", name="oidc_secret", create=True)) == 0
    made = capsys.readouterr().out.strip()
    assert len(made) >= 32
    monkeypatch.setattr("sys.stdin", io.StringIO("ThisIsMy_FAKE_Password6!\n"))
    assert cli.cmd_forgejo_secret(SimpleNamespace(action="put", name="admin_password", create=False)) == 0
    capsys.readouterr()
    assert cli.cmd_forgejo_secret(SimpleNamespace(action="get", name="admin_password", create=False)) == 0
    assert capsys.readouterr().out.strip() == "ThisIsMy_FAKE_Password6!"

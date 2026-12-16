"""Forgejo (design §86): its secrets in the platform store, the admin API, the agent's `forgejo` action, ctl.sh."""
import subprocess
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
    assert '"$ACTION" = forgejo' in agent and "forgejo/ctl.sh" in agent and "oidc|reset-admin|mirror|envrepo|runner|ensure" in agent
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


# --- F3 (design §87): health, the dashboard row, backup and restore, the update agent ----------------------------------

def test_the_dashboard_row_and_status_health(client, agent, monkeypatch):
    _admin_session(client)
    monkeypatch.setattr(forgejo, "probe", lambda timeout=3.0: (True, "answers; its database answers"))
    st = client.get("/api/admin/forgejo").json()
    assert st["health"] == {"ok": True, "detail": "answers; its database answers"}
    row = client.get("/api/dashboard/admin").json()["services"]
    assert row == [{"name": "forgejo", "display_name": "Forgejo (git hosting)", "status": "ok",
                    "message": "https://git.lab.test/ answers; its database answers", "url": "https://git.lab.test/"}]
    monkeypatch.setattr(forgejo, "probe", lambda timeout=3.0: (False, "doesn't answer (ConnectError)"))
    assert client.get("/api/dashboard/admin").json()["services"][0]["status"] == "error"
    monkeypatch.setattr(get_settings(), "forgejo_hostname", "")
    assert client.get("/api/dashboard/admin").json()["services"] == []              # a stack without Forgejo shows no row


def test_a_finished_init_container_is_not_an_alert():
    import re
    src = (ROOT / "app" / "labape" / "engine" / "stackmon.py").read_text(encoding="utf-8")
    rule = re.search(r're\.search\(r"([^"]+)", name\)', src).group(1)
    for n in ("labape-labape-forgejo-init-1", "labape-forgejo-init", "labape-labape-forgejo-init-12"):
        assert re.search(rule, n), n
    assert not re.search(rule, "labape-labape-forgejo-1")


def test_backup_restore_update_and_mail_cover_forgejo():
    backup = (ROOT / "deploy" / "stack-backup.sh").read_text(encoding="utf-8")
    restore = (ROOT / "deploy" / "stack-restore.sh").read_text(encoding="utf-8")
    agent = (ROOT / "deploy" / "update-agent" / "labape-update.sh").read_text(encoding="utf-8")
    ctl = (ROOT / "container" / "forgejo" / "ctl.sh").read_text(encoding="utf-8")
    cf = (ROOT / "container" / "compose.yaml").read_text(encoding="utf-8")
    assert "forgejo.dump" in backup and "labape-forgejo labape-forgejo-config labape-forgejo-conf" in backup
    assert "forgejo.dump" in restore and "labape-forgejo-conf" in restore and restore.index("forgejo.dump") < restore.index("syslog.dump")
    assert "forgejo-pre-update.dump" in agent and 'post-update.sh" run' in agent
    assert "post-update)" in ctl and "under 2 GB" in ctl and "ensure()" in ctl
    assert "FORGEJO__mailer__SMTP_ADDR: labape-mailpit" in cf
    assert (ROOT / "web" / "src" / "pages" / "Forgejo.tsx").is_file()


def _ctl_tree(tmp_path, env: str, meminfo_mb: int = 4096, services: str = "labape-forgejo"):
    """A copy of ctl.sh in a fake checkout with a stub `docker`, so `ensure` and `post-update` run for real."""
    import shutil
    c = tmp_path / "repo" / "container"
    (c / "forgejo").mkdir(parents=True)
    shutil.copy(ROOT / "container" / "forgejo" / "ctl.sh", c / "forgejo" / "ctl.sh")
    (c / ".env").write_text(env, encoding="utf-8")
    (c / "caddy").mkdir()
    (c / "caddy" / "web-tls.sh").write_text('#!/bin/bash\necho "web-tls $*" >> "$CALLS"\n', encoding="utf-8")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "docker").write_text(f'#!/bin/bash\necho "docker $*" >> "$CALLS"\ncase "$*" in *"config --services"*) echo "{services}";; esac\nexit 0\n', encoding="utf-8")
    (bin_ / "docker").chmod(0o755)
    mem = tmp_path / "meminfo"
    mem.write_text(f"MemTotal: {meminfo_mb * 1024} kB\n", encoding="utf-8")
    return c, bin_, mem


def _bash() -> str:
    """A POSIX bash: on Windows `bash` may be WSL's, which can't read these paths; Git for Windows' can."""
    import os
    import shutil
    if os.name == "nt":
        git_bash = Path("C:/Program Files/Git/usr/bin/bash.exe")
        if not git_bash.is_file():
            pytest.skip("needs Git for Windows' bash")
        return str(git_bash)
    if not shutil.which("bash"):
        pytest.skip("needs bash")
    return "bash"


def _run_ctl(tmp_path, args, env, **kw):
    import os
    c, bin_, mem = _ctl_tree(tmp_path, env, **kw)
    calls = tmp_path / "calls"
    calls.write_text("")
    e = dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}", CALLS=calls.as_posix(), FORGEJO_MEMINFO=mem.as_posix())
    r = subprocess.run([_bash(), (c / "forgejo" / "ctl.sh").as_posix(), *args], capture_output=True, text=True, env=e, timeout=120)
    return r, calls.read_text(), (c / ".env").read_text()


def test_ensure_derives_a_name_only_where_it_can(tmp_path):
    r, calls, env = _run_ctl(tmp_path / "a", ["ensure"], "LABAPE_HOSTNAME=labape.jlm.abq\nLABAPE_CADDYFILE=Caddyfile.names\n")
    assert r.returncode == 0, r.stderr
    assert "LABAPE_FORGEJO_HOSTNAME=git.jlm.abq" in env and "LABAPE_FORGEJO_SSH_PORT=2222" in env
    assert "web-tls renew" in calls and "up -d labape-api caddy labape-forgejo-init labape-forgejo" in calls
    r, calls, env = _run_ctl(tmp_path / "b", ["ensure"], "LABAPE_HOSTNAME=172.21.20.11\n")           # an address: no domain
    assert "no domain" in r.stdout and "LABAPE_FORGEJO_HOSTNAME" not in env and "up -d" not in calls
    r, calls, env = _run_ctl(tmp_path / "c", ["ensure"], "LABAPE_HOSTNAME=labape.jlm.abq\n", meminfo_mb=1024)   # a small host
    assert "under 2 GB" in r.stdout and "LABAPE_FORGEJO_HOSTNAME" not in env and "up -d" not in calls
    r, calls, env = _run_ctl(tmp_path / "d", ["post-update"], "LABAPE_HOSTNAME=labape.jlm.abq\n")
    assert "nothing to do" in r.stdout and "LABAPE_FORGEJO_HOSTNAME" not in env and "up -d" not in calls   # an update never sets it up
    r, calls, env = _run_ctl(tmp_path / "e", ["ensure"], "LABAPE_HOSTNAME=labape.jlm.abq\n", services="labape-api")
    assert "isn't part of this stack" in r.stdout and "LABAPE_FORGEJO_HOSTNAME" not in env                # parked by the installer


def test_mirror_is_queued_and_the_script_guards_its_input(client, agent):
    _admin_session(client)
    assert client.post("/api/admin/forgejo/mirror").json()["queued"] is True
    assert agent[-1][:2] == ("forgejo", "mirror")
    ctl = (ROOT / "container" / "forgejo" / "ctl.sh").read_text(encoding="utf-8")
    assert "https?://[^@[:space:]]+" in ctl                     # no credentials in the address, https or http only
    assert "-e FJ_TOKEN" in ctl and "drop_token" in ctl and 'mirror_interval\\":\\"8h0m0s' in ctl


def test_forgejo_can_be_set_up_from_the_admin_page(client, agent, monkeypatch):
    _admin_session(client)
    assert client.post("/api/admin/forgejo/deploy", json={"hostname": "git.other.test"}).status_code == 409   # already set up
    monkeypatch.setattr(get_settings(), "forgejo_hostname", "")
    monkeypatch.setattr(get_settings(), "public_url", "https://labape.lab.test")
    st = client.get("/api/admin/forgejo").json()
    assert st["installed"] is False and st["suggested_name"].startswith("git.")
    for bad in ("nodot", "has space.lab", "-x.lab", "1.2.3.4", get_settings().public_url.split("//")[1].split("/")[0].split(":")[0]):
        assert client.post("/api/admin/forgejo/deploy", json={"hostname": bad}).status_code == 422, bad
    sent = []
    monkeypatch.setattr(update, "write_request", lambda action, target, actor, **kw: sent.append((action, target, kw)) or {"id": "r1"})
    assert client.post("/api/admin/forgejo/deploy", json={"hostname": " Git.Lab.Test "}).json()["queued"] is True
    assert sent == [("forgejo", "ensure", {"name": "git.lab.test"})]
    agent_sh = (ROOT / "deploy" / "update-agent" / "labape-update.sh").read_text(encoding="utf-8")
    assert 'field "$U/processing.json" name' in agent_sh and 'ctl.sh" "$TARGET" $ARG' in agent_sh

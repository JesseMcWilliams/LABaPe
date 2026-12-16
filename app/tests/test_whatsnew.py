"""What's new and the catch-up after an update (plan Planning_Upgrade-Catch-Up.md)."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from labape import forgejo, update, version, whatsnew
from labape.config import get_settings
from labape.db import session_factory
from labape.engine import notifications
from labape.models import NotificationChannel, NotificationRule, utcnow

from test_api import _admin_session
from test_forgejo_f2 import _bash

ROOT = Path(__file__).resolve().parents[2]


def _tree(tmp_path: Path, env: str, old_agent: bool, services: str = "labape-forgejo"):
    """A fake checkout holding the release's post-update.sh and agent, a home with an installed agent, a stub docker."""
    repo = tmp_path / "repo"
    (repo / "container" / "update").mkdir(parents=True)
    (repo / "deploy" / "update-agent").mkdir(parents=True)
    shutil.copy(ROOT / "container" / "post-update.sh", repo / "container" / "post-update.sh")
    (repo / "deploy" / "update-agent" / "labape-update.sh").write_text("#!/bin/bash\n# new agent: bash post-update.sh run\n", encoding="utf-8")
    (repo / "container" / ".env").write_text(env, encoding="utf-8")
    (repo / "container" / "update" / "agent.json").write_text("{}", encoding="utf-8")
    home = tmp_path / "home"
    (home / ".local" / "libexec").mkdir(parents=True)
    agent = home / ".local" / "libexec" / "labape-update.sh"
    agent.write_text("#!/bin/bash\n# an old agent\n" if old_agent else "#!/bin/bash\n# new agent: bash post-update.sh run\n", encoding="utf-8")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "docker").write_text(f'#!/bin/bash\ncase "$*" in *"config --services"*) echo "{services}";; esac\nexit 0\n', encoding="utf-8")
    (bin_ / "docker").chmod(0o755)
    return repo, home, agent, bin_


def _run(tmp_path: Path, mode: list[str], env: str = "LABAPE_HOSTNAME=director.jlm.abq\n", old_agent: bool = True, **kw):
    repo, home, agent, bin_ = _tree(tmp_path, env, old_agent, **kw)
    e = dict(os.environ, HOME=home.as_posix(), PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}")
    r = subprocess.run([_bash(), (repo / "container" / "post-update.sh").as_posix(), *mode], capture_output=True, text=True, env=e, timeout=60)
    return r, repo / "container" / "update", agent


def test_run_refreshes_the_agent_and_offers_forgejo(tmp_path):
    r, u, agent = _run(tmp_path, ["run", "v0.8.4", "v0.8.5"])
    assert r.returncode == 0, r.stderr
    assert "new agent" in agent.read_text(encoding="utf-8")
    notes = {n["id"]: n for n in json.loads((u / "whatsnew.json").read_text(encoding="utf-8"))["notes"]}
    assert set(notes) == {"agent-refreshed", "forgejo-offer"}
    assert "git.jlm.abq" in notes["forgejo-offer"]["body"] and notes["forgejo-offer"]["link"] == "admin/forgejo"
    assert json.loads((u / "catchup.json").read_text(encoding="utf-8"))["release"] == "v0.8.5"
    assert json.loads((u / "agent.json").read_text(encoding="utf-8"))["sha256"]
    # run again on the same files: the offer is replaced, not doubled
    e = dict(os.environ, HOME=(tmp_path / "home").as_posix(), PATH=f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    subprocess.run([_bash(), (tmp_path / "repo" / "container" / "post-update.sh").as_posix(), "run"], capture_output=True, text=True, env=e, timeout=60)
    assert [n["id"] for n in json.loads((u / "whatsnew.json").read_text(encoding="utf-8"))["notes"]].count("forgejo-offer") == 1


def test_no_offer_when_forgejo_is_set_up_or_parked(tmp_path):
    r, u, _ = _run(tmp_path / "a", ["run"], env="LABAPE_HOSTNAME=x.lab\nLABAPE_FORGEJO_HOSTNAME=git.lab\n", old_agent=False)
    assert not (u / "whatsnew.json").exists()                   # a current agent, Forgejo set up: nothing to report
    r, u, _ = _run(tmp_path / "b", ["run"], old_agent=False, services="labape-api")
    assert not (u / "whatsnew.json").exists()                   # parked by the installer


def test_the_bridge_replaces_an_old_agent_and_queues_the_catch_up_once(tmp_path):
    r, u, agent = _run(tmp_path, ["bridge"])
    assert r.returncode == 0, r.stderr
    assert "new agent" in agent.read_text(encoding="utf-8")
    req = json.loads((u / "request.json").read_text(encoding="utf-8"))
    assert req["action"] == "post_update" and req["requested_by"] == "update"
    r, u, _ = _run(tmp_path / "again", ["bridge"], old_agent=False)         # a current agent needs no bridge
    assert not (u / "request.json").exists()


def test_wiring_agent_stores_dockerfile():
    agent = (ROOT / "deploy" / "update-agent" / "labape-update.sh").read_text(encoding="utf-8")
    assert 'post-update.sh" run' in agent and '"$ACTION" = post_update' in agent and "post-update.sh" in agent
    stores = (ROOT / "container" / "stores" / "stores.sh").read_text(encoding="utf-8")
    assert 'post-update.sh" bridge' in stores
    assert "CHANGELOG.md" in (ROOT / "container" / "Dockerfile").read_text(encoding="utf-8")


def _setup_update_dir(tmp_path, monkeypatch, notes):
    d = tmp_path / "update"
    d.mkdir()
    (d / "whatsnew.json").write_text(json.dumps({"notes": notes}), encoding="utf-8")
    monkeypatch.setattr(get_settings(), "update_dir", d)
    return d


def test_api_lists_releases_and_notes_and_remembers_what_was_read(client, tmp_path, monkeypatch):
    _admin_session(client)
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n- later\n\n## [0.8.5] - 2026-12-16\n\n- five\n\n## [0.8.4] - 2026-11-21\n\n- four\n\n## [0.8.3] - 2026-11-17\n\n- three\n",
        encoding="utf-8")
    monkeypatch.setattr(get_settings(), "help_dir", tmp_path)
    monkeypatch.setattr(version, "current", lambda: "v0.8.5-3-gabc")
    _setup_update_dir(tmp_path, monkeypatch, [{"id": "n1", "level": "info", "title": "T", "body": "B", "link": "", "release": "v0.8.5", "at": "2026-12-16T00:00:00+00:00"}])
    d = client.get("/api/admin/whatsnew").json()
    assert [r["version"] for r in d["releases"]] == ["v0.8.5"] and d["unseen"] == 2 and d["notes"][0]["id"] == "n1"   # first look: the current release
    d = client.post("/api/admin/whatsnew/notes/n1/dismiss").json()
    assert d["notes"] == [] and d["unseen"] == 1
    d = client.post("/api/admin/whatsnew/seen").json()
    assert d["seen"] == "v0.8.5-3-gabc" and d["releases"] == [] and d["unseen"] == 0
    monkeypatch.setattr(version, "current", lambda: "v0.8.6")
    (tmp_path / "CHANGELOG.md").write_text("## [0.8.6] - 2026-12-20\n\n- six\n\n## [0.8.5] - 2026-12-16\n\n- five\n", encoding="utf-8")
    d = client.get("/api/admin/whatsnew").json()
    assert [r["version"] for r in d["releases"]] == ["v0.8.6"]             # only what is newer than the one read


def test_a_forgejo_offer_goes_away_once_forgejo_is_set_up(client, tmp_path, monkeypatch):
    _admin_session(client)
    _setup_update_dir(tmp_path, monkeypatch, [{"id": "forgejo-offer", "level": "info", "title": "F", "body": "B", "link": "", "release": "v1", "at": "2026-12-16T00:00:00+00:00"}])
    assert [n["id"] for n in client.get("/api/admin/whatsnew").json()["notes"]] == ["forgejo-offer"]
    monkeypatch.setattr(get_settings(), "forgejo_hostname", "git.lab.test")
    assert client.get("/api/admin/whatsnew").json()["notes"] == []


def test_only_admins_read_it(client):
    assert client.get("/api/admin/whatsnew").status_code in (401, 403)


def test_the_notes_are_sent_once_to_rules_that_ask(app, tmp_path, monkeypatch):
    d = _setup_update_dir(tmp_path, monkeypatch, [{"id": "n1", "level": "info", "title": "Agent", "body": "was old", "link": "", "release": "v1", "at": "2026-12-16T00:00:00+00:00", "notified": False}])
    sent = []
    monkeypatch.setattr(notifications, "send", lambda db, ch, title, lines: sent.append((ch.name, title, lines)))
    with session_factory()() as db:
        ch = NotificationChannel(name="hook", kind="webhook", enabled=True, config={})
        db.add(ch)
        db.flush()
        db.add(NotificationRule(name="r", channel_ids=[ch.id], send_whatsnew=True))
        db.add(NotificationRule(name="quiet", channel_ids=[ch.id], send_whatsnew=False))
        db.commit()
        now = utcnow()
        assert notifications.whatsnew(db, now) == 1
        assert notifications.whatsnew(db, now) == 0                        # once
    assert sent and sent[0][2] == ["Agent: was old"]
    assert json.loads((d / "whatsnew.json").read_text(encoding="utf-8"))["notes"][0]["notified"] is True

"""The mail port's published address (design §93): Admin -> Mail asks the update agent to set LABAPE_MAIL_BIND."""
import json
from pathlib import Path

import pytest

from labape import stack_mail, update
from labape.config import get_settings

from test_api import _admin_session

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def agent(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "update_dir", tmp_path)
    monkeypatch.setattr(update, "agent_installed", lambda: True)
    monkeypatch.setattr(update, "busy", lambda: False)
    monkeypatch.setattr(stack_mail, "available", lambda: True)
    sent = []
    monkeypatch.setattr(update, "write_request", lambda a, t, actor, **kw: sent.append((a, t, kw)) or {"id": "r1"})
    return sent, tmp_path


def test_listen_queues_the_agent_and_rejects_odd_addresses(client, agent):
    sent, _ = agent
    _admin_session(client)
    assert client.put("/api/admin/mail/listen", json={"address": "172.21.21.16"}).json() == {"queued": True, "address": "172.21.21.16"}
    assert sent == [("mail", "listen", {"address": "172.21.21.16"})]
    for bad in ("", "pi1", "999.1.1.1", "1.2.3"):
        assert client.put("/api/admin/mail/listen", json={"address": bad}).status_code == 422
    assert len(sent) == 1


def test_listen_needs_the_agent_and_a_free_one(client, agent, monkeypatch):
    _admin_session(client)
    monkeypatch.setattr(update, "busy", lambda: True)
    assert client.put("/api/admin/mail/listen", json={"address": "172.21.21.16"}).status_code == 409
    monkeypatch.setattr(update, "busy", lambda: False)
    monkeypatch.setattr(update, "agent_installed", lambda: False)
    assert client.put("/api/admin/mail/listen", json={"address": "172.21.21.16"}).status_code == 409


def test_status_shows_what_the_agent_last_set(client, agent):
    _, folder = agent
    assert stack_mail.listen_state() == ""
    (folder / "mail.json").write_text(json.dumps({"listen": "172.21.21.16", "at": "2026-12-15T21:00:00Z"}), encoding="utf-8")
    assert stack_mail.listen_state() == "172.21.21.16"


def test_the_agent_refreshes_itself_after_an_update():
    text = (ROOT / "deploy" / "update-agent" / "labape-update.sh").read_text(encoding="utf-8")
    tail = text[text.index("wait_healthy \"$HEALTH_SECONDS\"; then"):]
    assert tail.index("post-update.sh") < tail.index("status succeeded done")           # the catch-up installs the agent (design 94)
    script = (ROOT / "container" / "post-update.sh").read_text(encoding="utf-8")
    assert '$MINE.new" && mv -f' in script


def test_the_agent_has_the_action():
    text = (ROOT / "deploy" / "update-agent" / "labape-update.sh").read_text(encoding="utf-8")
    block = text[text.index('"$ACTION" = mail'):text.index('"$ACTION" = dns')]
    assert "LABAPE_MAIL_BIND" in block and "labape-mailpit" in block and "mail.json" in block

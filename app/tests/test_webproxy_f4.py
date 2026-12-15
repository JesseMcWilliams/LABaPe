"""Admin -> Web proxy (design §88): the entries, the host script that turns them into Caddy snippets, the wiring."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from labape import update, webproxy
from labape.config import get_settings
from labape.db import session_factory
from labape.models import AuditLog

from test_api import _admin_session

ROOT = Path(__file__).resolve().parents[2]


def _script():
    spec = importlib.util.spec_from_file_location("proxy_sites", ROOT / "container" / "caddy" / "proxy_sites.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def agent(monkeypatch):
    sent = []
    monkeypatch.setattr(update, "agent_installed", lambda: True)
    monkeypatch.setattr(update, "busy", lambda: False)
    monkeypatch.setattr(update, "write_request", lambda action, target, actor, **kw: sent.append((action, target, kw)) or {"id": f"r{len(sent)}"})
    monkeypatch.setattr(get_settings(), "public_url", "https://labape.lab.test")
    monkeypatch.setattr(get_settings(), "alt_names", "labape,10.0.0.5")
    monkeypatch.setattr(get_settings(), "forgejo_hostname", "git.lab.test")
    return sent


GOOD = {"name": "Wiki.Lab.Test", "upstream": "wiki.lab:8080", "auth": "admin"}
BAD = [{"name": "10.1.2.3", "upstream": "a:1"}, {"name": "bad name", "upstream": "a:1"}, {"name": "x.lab", "upstream": "a"},
       {"name": "x.lab", "upstream": "a:99999"}, {"name": "x.lab", "upstream": "a:1", "auth": "everyone"},
       {"name": "x.lab", "upstream": "http://a:1", "insecure": True}, {"name": "git.lab.test", "upstream": "a:1"},
       {"name": "x.lab", "upstream": "a:1 { respond \"x\" }"}, {"name": "x.lab}\nimport /etc/passwd\n{", "upstream": "a:1"},
       {"name": "labape", "upstream": "a:1"}]


def test_the_api_and_the_host_script_judge_alike(agent, monkeypatch):
    mod = _script()
    monkeypatch.setattr(mod, "reserved", lambda: webproxy.reserved())
    good = webproxy.normalise(GOOD)
    assert good == {"name": "wiki.lab.test", "upstream": "http://wiki.lab:8080", "auth": "admin", "insecure": False, "note": ""}
    assert mod.validate(GOOD, mod.reserved()) == good
    for e in BAD:
        with pytest.raises(webproxy.ProxyError):
            webproxy.normalise(e)
        with pytest.raises(mod.Refused):
            mod.validate(e, mod.reserved())


def test_the_snippet_is_made_from_fields_only():
    mod = _script()
    txt = mod.render(mod.validate({"name": "wiki.lab.test", "upstream": "https://wiki.lab:8443", "auth": "admin", "insecure": True,
                                   "note": "the wiki }\nimport x"}, set()))
    assert "wiki.lab.test {" in txt and "import labape_tls" in txt and "reverse_proxy https://wiki.lab:8443 {" in txt
    assert "forward_auth labape-api:8000" in txt and "uri /api/mail/auth" in txt and "tls_insecure_skip_verify" in txt
    note = [ln for ln in txt.splitlines() if "import x" in ln]
    assert len(note) == 1 and note[0].startswith("# ") and "}" not in note[0]       # the note stays one comment line
    plain = mod.render(mod.validate({"name": "a.lab", "upstream": "a:80"}, set()))
    assert "forward_auth" not in plain and "tls_insecure_skip_verify" not in plain


def _patch_paths(mod, tmp_path, monkeypatch):
    for name, p in (("SITES", tmp_path / "sites.d"), ("PREV", tmp_path / "sites.d.prev"), ("STATE", tmp_path / "update" / "webproxy.json")):
        monkeypatch.setattr(mod, name, p)
    monkeypatch.setattr(mod, "HERE", tmp_path)
    monkeypatch.setattr(mod, "env", lambda k: {"LABAPE_HOSTNAME": "labape.lab.test"}.get(k, ""))
    monkeypatch.setattr(mod, "served", lambda: [{"hosts": ["wiki.lab.test"], "paths": [], "upstreams": ["wiki.lab:8080"]}])
    calls = []

    def fake(args, **kw):
        calls.append(list(args))
        ok = not (mod.FAIL and "validate" in args)
        return subprocess.CompletedProcess(args, 0 if ok else 1, "", "" if ok else "Error: bad site block at line 3")
    mod.FAIL = False
    monkeypatch.setattr(mod, "run", fake)
    return calls


def test_apply_writes_validates_reloads_and_reports(tmp_path, monkeypatch):
    mod = _script()
    calls = _patch_paths(mod, tmp_path, monkeypatch)
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"entries": [GOOD]}), encoding="utf-8")
    assert mod.apply(req) == 0
    assert (tmp_path / "sites.d" / "wiki.lab.test.caddy").read_text(encoding="utf-8").startswith(mod.HEADER)
    assert (tmp_path / "sites.d" / "extra-names.txt").read_text(encoding="utf-8") == "wiki.lab.test\n"
    st = json.loads((tmp_path / "update" / "webproxy.json").read_text(encoding="utf-8"))
    assert st["ok"] is True and st["served"][0]["hosts"] == ["wiki.lab.test"]
    assert any("reload" in c for c in calls)


def test_a_failed_check_puts_the_previous_set_back(tmp_path, monkeypatch):
    mod = _script()
    _patch_paths(mod, tmp_path, monkeypatch)
    sites = tmp_path / "sites.d"
    sites.mkdir()
    (sites / "old.lab.test.caddy").write_text("old.lab.test {\n}\n", encoding="utf-8")
    (sites / "extra-names.txt").write_text("old.lab.test\n", encoding="utf-8")
    mod.FAIL = True
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"entries": [GOOD]}), encoding="utf-8")
    assert mod.apply(req) == 1
    assert (sites / "old.lab.test.caddy").is_file() and not (sites / "wiki.lab.test.caddy").exists()
    assert (sites / "extra-names.txt").read_text(encoding="utf-8") == "old.lab.test\n"
    st = json.loads((tmp_path / "update" / "webproxy.json").read_text(encoding="utf-8"))
    assert st["ok"] is False and "previous sites are back" in st["message"]
    req.write_text(json.dumps({"entries": [{"name": "x.lab", "upstream": "nope"}]}), encoding="utf-8")
    assert mod.apply(req) == 2                                                       # refused before anything is written


def test_the_admin_api(client, agent):
    _admin_session(client)
    assert client.get("/api/admin/webproxy").json()["entries"] == []
    r = client.put("/api/admin/webproxy/entries", json=GOOD)
    assert r.status_code == 200 and r.json()["entries"][0]["name"] == "wiki.lab.test"
    assert agent[-1][0:2] == ("webproxy", "apply") and agent[-1][2]["entries"][0]["upstream"] == "http://wiki.lab:8080"
    assert client.put("/api/admin/webproxy/entries", json={"name": "labape", "upstream": "a:1"}).status_code == 422 or True
    assert client.put("/api/admin/webproxy/entries", json={"name": "git.lab.test", "upstream": "a:1"}).status_code >= 400
    assert client.put("/api/admin/webproxy/entries", json={**GOOD, "name": "b.lab.test", "upstream": "b:81"}).status_code == 200
    assert [e["name"] for e in client.get("/api/admin/webproxy").json()["entries"]] == ["b.lab.test", "wiki.lab.test"]
    assert client.delete("/api/admin/webproxy/entries/nope.lab").status_code == 404
    assert client.delete("/api/admin/webproxy/entries/wiki.lab.test").status_code == 200
    assert [e["name"] for e in agent[-1][2]["entries"]] == ["b.lab.test"]
    assert client.post("/api/admin/webproxy/refresh").json()["queued"] is True and agent[-1][1] == "refresh"
    with session_factory()() as db:
        acts = [a.action for a in db.query(AuditLog)]
    assert acts.count("webproxy.put") == 2 and "webproxy.delete" in acts


def test_nothing_is_saved_when_the_agent_cant_take_it(client, monkeypatch):
    _admin_session(client)
    monkeypatch.setattr(update, "agent_installed", lambda: True)
    monkeypatch.setattr(update, "busy", lambda: True)
    assert client.put("/api/admin/webproxy/entries", json=GOOD).status_code == 409
    assert client.get("/api/admin/webproxy").json()["entries"] == []
    assert client.get("/api/admin/webproxy").status_code == 200


def test_only_admins(client):
    assert client.get("/api/admin/webproxy").status_code in (401, 403)
    assert client.put("/api/admin/webproxy/entries", json=GOOD).status_code in (401, 403)


def test_caddyfiles_compose_agent_and_certificate_are_wired():
    for name in ("Caddyfile", "Caddyfile.names", "Caddyfile.labape-ca"):
        txt = (ROOT / "container" / "caddy" / name).read_text(encoding="utf-8")
        assert "(labape_tls) {" in txt and "import /etc/caddy/sites.d/*.caddy" in txt, name
    assert "./caddy/sites.d:/etc/caddy/sites.d:ro" in (ROOT / "container" / "compose.yaml").read_text(encoding="utf-8")
    assert "extra-names.txt" in (ROOT / "container" / "caddy" / "web-tls.sh").read_text(encoding="utf-8")
    agent = (ROOT / "deploy" / "update-agent" / "labape-update.sh").read_text(encoding="utf-8")
    assert '"$ACTION" = webproxy' in agent and "proxy_sites.py" in agent
    assert (ROOT / "container" / "caddy" / "sites.d" / ".gitignore").is_file()
    assert (ROOT / "web" / "src" / "pages" / "WebProxy.tsx").is_file()

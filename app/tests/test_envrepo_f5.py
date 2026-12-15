"""Environment definitions in Forgejo (design §90): committed on change, never a dependency, the Source section."""
import base64
import json

import httpx
import pytest

from labape import envrepo, forgejo
from labape.config import get_settings
from labape.db import session_factory
from labape.models import Environment, KvmHost


class FakeForgejo:
    def __init__(self):
        self.files, self.commits, self.calls = {}, [], []

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "token ThisIsMy_FAKE_Password6!"
        self.calls.append((request.method, request.url.path))
        path = request.url.path.split("/contents/", 1)[-1]
        if "/contents/" in request.url.path:
            if request.method == "GET":
                return httpx.Response(200, json={"sha": self.files[path][1]}) if path in self.files else httpx.Response(404)
            body = json.loads(request.content)
            if request.method in ("PUT", "POST"):
                assert (request.method == "PUT") == (path in self.files) == ("sha" in body)    # PUT changes (naming the sha), POST makes
                self.files[path] = (base64.b64decode(body["content"]).decode(), f"sha{len(self.commits)}")
            else:
                assert body["sha"] == self.files[path][1]
                del self.files[path]
            self.commits.append(body["message"])
            return httpx.Response(201 if request.method in ("PUT", "POST") else 200, json={})
        if request.url.path.endswith("/commits"):
            return httpx.Response(200, json=[{"sha": "abcdef0123456789", "commit": {"message": self.commits[-1] + "\n",
                                  "committer": {"date": "2026-12-15T10:00:00Z"}}}] if self.commits else [])
        return httpx.Response(404)


@pytest.fixture()
def fake(monkeypatch):
    f = FakeForgejo()
    monkeypatch.setattr(get_settings(), "forgejo_hostname", "git.lab.test")
    monkeypatch.setattr(get_settings(), "forgejo_ssh_port", 2222)
    monkeypatch.setattr(envrepo, "_client", lambda db: httpx.Client(base_url=envrepo.API, headers={"Authorization": "token ThisIsMy_FAKE_Password6!"},
                                                                     transport=httpx.MockTransport(f.handler)))
    return f


def _env(db):
    db.merge(KvmHost(id=1, name="kvm1", libvirt_uri="qemu:///system", vm_storage_path="/v", template_storage_path="/t",
                     bridge="br1", concurrency_limit=2, enabled=True))
    e = Environment(name="srclab", kvm_host_id=1, created_by="t", status="new",
                    spec={"host_groups": [{"name": "app", "os": "ubuntu", "roles": ["linux_server"]}]})
    db.add(e)
    db.commit()
    return e


def test_record_update_forget_and_source(db_reset, fake):
    with session_factory()() as db:
        e = _env(db)
        assert envrepo.record(db, e, "created", "alice") and fake.commits == ["srclab: created by alice"]
        doc = json.loads(fake.files["srclab/environment.json"][0])
        assert doc["name"] == "srclab" and doc["kvm_host"] == "kvm1" and doc["spec"]["host_groups"][0]["name"] == "app"
        e.status = "deployed"
        assert envrepo.record(db, e, "deployed", "alice")
        assert json.loads(fake.files["srclab/environment.json"][0])["status"] == "deployed" and len(fake.commits) == 2
        s = envrepo.source(db, e)
        assert s["available"] and s["recorded"] and s["last"]["sha"] == "abcdef0123" and s["file_url"].endswith("/labape/environments/src/branch/main/srclab/environment.json")
        assert s["clone_ssh"] == "ssh://git@git.lab.test:2222/labape/environments.git"
        assert envrepo.forget(db, "srclab", "alice") and "srclab/environment.json" not in fake.files
        assert envrepo.forget(db, "srclab", "alice") is False                      # nothing left: not an error


def test_no_forgejo_no_token_and_failures_never_raise(db_reset, monkeypatch):
    monkeypatch.setattr(get_settings(), "forgejo_hostname", "")
    with session_factory()() as db:
        e = _env(db)
        assert envrepo.record(db, e, "created", "a") is False and envrepo.source(db, e)["available"] is False
        monkeypatch.setattr(get_settings(), "forgejo_hostname", "git.lab.test")
        assert envrepo.record(db, e, "created", "a") is False                      # no token stored yet
        assert "isn't set up" in envrepo.source(db, e)["reason"]
        monkeypatch.setattr(envrepo, "_client", lambda db: httpx.Client(base_url=envrepo.API, transport=httpx.MockTransport(
            lambda r: (_ for _ in ()).throw(httpx.ConnectError("down")))))
        assert envrepo.record(db, e, "created", "a") is False and "doesn't answer" in envrepo.source(db, e)["reason"]


def test_mirror_status_and_the_runner_op(monkeypatch, db_reset):
    monkeypatch.setattr(get_settings(), "forgejo_hostname", "git.lab.test")
    with session_factory()() as db:
        assert forgejo.mirror_status(db) is None                                   # no API token yet
        forgejo.put(db, "api_token", "ThisIsMy_FAKE_Password6!")
        monkeypatch.setattr(forgejo.httpx, "get", lambda url, **kw: httpx.Response(200, json={"mirror_updated": "2026-12-15T10:00:00Z"}))
        m = forgejo.mirror_status(db)
        assert m["exists"] and m["updated"] == "2026-12-15T10:00:00Z" and m["user_docs_url"].endswith("/labape/LABaPe/src/branch/main/User_Docs")
        monkeypatch.setattr(forgejo.httpx, "get", lambda url, **kw: (_ for _ in ()).throw(httpx.ConnectError("down")))
        assert forgejo.mirror_status(db)["exists"] is False
    assert "runner" in forgejo.OPS

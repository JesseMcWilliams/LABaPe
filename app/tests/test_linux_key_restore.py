"""A Linux VM that lost LABaPe's SSH key gets it back through the guest agent (2026-12-15)."""
import base64
import json
import subprocess

import pytest
import yaml

from labape import env_accounts as EA
from labape.db import session_factory
from labape.engine import engine_secrets, power, vmaccess
from labape.models import Environment, KvmHost
from labape.security import put_secret

from test_api import _admin_session, _host

PUB = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeFakeFakeFakeFakeFakeFakeFakeFake12345 labape-bootstrap"
SPEC = {"host_groups": [{"name": "web", "os": "rocky9", "count": 2, "roles": ["linux_server"]}]}


class FakeVirsh:
    """virsh qemu-agent-command for guest-exec: records scripts, answers per VM (exit code, output)."""

    def __init__(self, results=None, broken=(), no_ssh_add=False):
        self.scripts, self.results, self.broken = {}, results or {}, set(broken)
        self.added, self.no_ssh_add = {}, no_ssh_add

    def __call__(self, uri, *args, timeout=60):
        cmd, name, payload = args[0], args[1], json.loads(args[2])
        if name in self.broken:
            return subprocess.CompletedProcess(args, 1, "", "error: Guest agent is not responding")
        if payload["execute"] == "guest-ssh-add-authorized-keys":
            if self.no_ssh_add:
                return subprocess.CompletedProcess(args, 1, "", "error: command guest-ssh-add-authorized-keys has not been found")
            self.added[name] = payload["arguments"]
            return subprocess.CompletedProcess(args, 0, json.dumps({"return": {}}), "")
        if payload["execute"] == "guest-exec":
            self.scripts[name] = payload["arguments"]["arg"][1]
            return subprocess.CompletedProcess(args, 0, json.dumps({"return": {"pid": 7}}), "")
        code, out = self.results.get(name, (0, ""))
        return subprocess.CompletedProcess(args, 0, json.dumps({"return": {
            "exited": True, "exitcode": code, "out-data": base64.b64encode(out.encode()).decode()}}), "")


def _env(db):
    db.merge(KvmHost(id=1, name="kvm1", libvirt_uri="qemu:///system", vm_storage_path="/v", template_storage_path="/t",
                     bridge="br1", concurrency_limit=2, enabled=True))
    e = Environment(name="keylab", kvm_host_id=1, created_by="t", status="deployed", spec=dict(SPEC))
    db.add(e)
    db.commit()
    inv = {"all": {"hosts": {"web1": {"ansible_user": "labape"}, "web2": {"ansible_user": "labape"}},
                   "children": {"linux_server": {"hosts": {"web1": {}, "web2": {}}}}}}
    put_secret(db, f"environment/{e.id}/inventory", yaml.safe_dump(inv))
    put_secret(db, engine_secrets.SSH_PUB, PUB)
    return e


class Log:
    def __init__(self):
        self.text = ""

    def write(self, m):
        self.text += m


def test_the_agents_own_command_is_used_first(db_reset):
    with session_factory()() as db:
        e = _env(db)
        v = FakeVirsh()
        out = vmaccess.restore_linux_access(db, e, ["web1", "web2"], Log(), vms=power.Vms("qemu:///system", v))
        assert out == {"web1": "restored", "web2": "restored"} and not v.scripts          # no shell needed
        assert v.added["web1"] == {"username": "labape", "keys": [PUB], "reset": False}


def test_the_key_goes_back_through_the_agent(db_reset):
    with session_factory()() as db:
        e = _env(db)
        v = FakeVirsh(results={"web2": (1, "no such user")}, no_ssh_add=True)       # an older agent: guest-exec instead
        log = Log()
        out = vmaccess.restore_linux_access(db, e, ["web1", "web2"], log, vms=power.Vms("qemu:///system", v))
        assert out["web1"] == "restored" and "the guest said: no such user" in out["web2"]
        s = v.scripts["web1"]
        assert PUB in s and "authorized_keys" in s and "u='labape'" in s and "chmod 600" in s and "restorecon" in s
        assert "put back through the guest agent" in log.text


def test_it_refuses_odd_keys_and_names_and_reports_a_missing_agent(db_reset):
    with session_factory()() as db:
        e = _env(db)
        v = power.Vms("qemu:///system", FakeVirsh(broken={"web1"}))
        assert "guest agent" in vmaccess.restore_linux_access(db, e, ["web1"], Log(), vms=v)["web1"]
        assert "not one of" in vmaccess.restore_linux_access(db, e, ["nope"], Log(), vms=v)["nope"]
        put_secret(db, engine_secrets.SSH_PUB, "ssh-ed25519 AAAA'; rm -rf / #")
        assert "no usable public key" in vmaccess.restore_linux_access(db, e, ["web1"], Log(), vms=v)["web1"]


def test_an_account_rotation_restores_the_key_and_tries_again(client, monkeypatch):
    _admin_session(client)
    _host(client)
    with session_factory()() as db:
        e = _env(db)
        EA.set_accounts(db, e, [{"name": "tester", "kind": "local", "hosts": ["linux_server"]}])
        seen = []

        def fake_ansible(inv, pattern, module, args, extra=None, **kw):
            seen.append(pattern)
            out = vmaccess.Outcome()
            out.errors = {}
            for h in pattern.split(":"):
                if h == "web2" and len(seen) == 1:
                    out[h], out.errors[h] = "unreachable", "Failed to connect to the host via ssh: Permission denied (publickey,password)."
                else:
                    out[h] = "changed"
            return out

        restored = []
        monkeypatch.setattr(vmaccess, "_ansible", fake_ansible)
        monkeypatch.setattr(vmaccess, "restore_linux_access", lambda db_, env_, hosts, log, vms=None: restored.append(hosts) or {h: "restored" for h in hosts})
        monkeypatch.setattr(EA, "restore_linux_access", vmaccess.restore_linux_access, raising=False)
        assert EA.rotate(db, e, "tester", Log()) == "2 host(s) updated"
        assert restored == [["web2"]] and seen == ["web1:web2", "web2"]
        # And when it can't be restored, the error says so.
        seen.clear()
        monkeypatch.setattr(vmaccess, "restore_linux_access", lambda db_, env_, hosts, log, vms=None: {h: "no guest agent" for h in hosts})
        with pytest.raises(vmaccess.AccessError, match="couldn't be put back: no guest agent"):
            EA.rotate(db, e, "tester", Log())

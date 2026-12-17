"""The internal DNS (design §92): the records, the files written for CoreDNS, the admin API, the agent and compose wiring."""
from pathlib import Path

import pytest

from labape import internaldns as dns
from labape import update, webproxy
from labape.config import get_settings
from labape.db import session_factory
from labape.models import Environment, IpAllocation, KvmHost, Network

from test_api import _admin_session

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def stack(monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "public_url", "https://labape.lab.test")
    monkeypatch.setattr(s, "forgejo_hostname", "git.lab.test")
    monkeypatch.setattr(s, "alt_names", "labape.alt.test")
    monkeypatch.setattr(s, "update_dir", tmp_path)
    monkeypatch.setattr(update, "agent_installed", lambda: True)
    monkeypatch.setattr(update, "busy", lambda: False)
    sent = []
    monkeypatch.setattr(update, "write_request", lambda a, t, actor, **kw: sent.append((a, t, kw)) or {"id": "r1"})
    return sent


def _vm(db):
    db.merge(KvmHost(id=1, name="kvm1", libvirt_uri="qemu:///system", vm_storage_path="/v", template_storage_path="/t",
                     bridge="br1", concurrency_limit=2, enabled=True))
    db.merge(Network(id=1, name="lan", cidr="10.0.0.0/24"))
    e = Environment(name="lab9", kvm_host_id=1, created_by="t", status="deployed", spec={})
    gone = Environment(name="old", kvm_host_id=1, created_by="t", status="destroyed", spec={})
    db.add_all([e, gone])
    db.commit()
    db.add_all([IpAllocation(network_id=1, address="10.0.0.5", environment_id=e.id, vm_name="App1"),
                IpAllocation(network_id=1, address="10.0.0.6", environment_id=gone.id, vm_name="x")])
    db.commit()


def test_settings_and_manual_records_are_checked():
    assert dns.check_settings("172.21.20.11", ["1.1.1.1", " "]) == ("172.21.20.11", ["1.1.1.1"])
    for bad in ("999.1.1.1", "::1", "0.0.0.0", "224.0.0.1", "host"):
        with pytest.raises(dns.DnsError):
            dns.check_settings(bad, [])
    with pytest.raises(dns.DnsError):
        dns.check_settings("", ["1.1.1.1"] * 5)
    assert dns.check_manual([{"name": "Wiki.Lab.Test.", "address": "10.0.0.9", "note": "x"}])[0]["name"] == "wiki.lab.test"
    for bad in ([{"name": "bad name", "address": "10.0.0.9"}], [{"name": "10.0.0.1", "address": "10.0.0.9"}],
                [{"name": "a.lab", "address": "x"}], [{"name": "a.lab", "address": "10.0.0.1"}] * 2):
        with pytest.raises(dns.DnsError):
            dns.check_manual(bad)


def test_records_and_the_files(db_reset, stack):
    with session_factory()() as db:
        _vm(db)
        webproxy.save(db, [{"name": "wiki.lab.test", "upstream": "http://w:80", "auth": "none", "insecure": False, "note": "n"}])
        dns.save(db, {"enabled": True, "address": "10.0.0.2", "upstream": ["9.9.9.9"], "manual": [{"name": "nas.lab.test", "address": "10.0.0.50", "note": ""}]})
        recs = {r["name"]: r for r in dns.records(db)}
        assert recs["labape.lab.test"]["address"] == "10.0.0.2" and recs["git.lab.test"]["source"] == "stack" and "labape.alt.test" in recs
        assert recs["wiki.lab.test"]["source"] == "proxy" and recs["nas.lab.test"]["address"] == "10.0.0.50"
        assert recs["app1.lab9.lab.test"]["address"] == "10.0.0.5" and not any("old" in n for n in recs)     # a destroyed environment's VMs are gone
        assert dns.domain() == "lab.test"
        assert dns.sync(db) is True and dns.sync(db) is False                                                 # written once, then unchanged
        hosts = (dns.folder() / "hosts").read_text()
        assert "10.0.0.5 app1.lab9.lab.test" in hosts and "10.0.0.2 git.lab.test" in hosts
        core = (dns.folder() / "Corefile").read_text()
        assert ".:5353" in core and "forward . 9.9.9.9" in core and "reload" in core and "fallthrough" in core
        dns.save(db, {**dns.config(db), "upstream": []})
        assert "forward . /etc/resolv.conf" in dns.corefile_text(dns.config(db))
        dns.save(db, {**dns.config(db), "enabled": False})
        assert dns.sync(db) is False                                                                          # off: nothing written


def test_a_manual_record_never_shadows_a_stack_name(db_reset, stack):
    with session_factory()() as db:
        dns.save(db, {"enabled": True, "address": "10.0.0.2", "upstream": [], "manual": [{"name": "git.lab.test", "address": "10.9.9.9", "note": ""}]})
        assert {r["name"]: r["address"] for r in dns.records(db)}["git.lab.test"] == "10.0.0.2"


def test_the_admin_api(client, stack):
    _admin_session(client)
    r = client.put("/api/admin/dns/settings", json={"address": "10.0.0.2", "upstream": ["1.1.1.1"]})
    assert r.status_code == 200 and r.json()["address"] == "10.0.0.2"
    assert client.put("/api/admin/dns/settings", json={"address": "nope", "upstream": []}).status_code == 422
    assert client.put("/api/admin/dns/manual", json={"name": "nas.lab.test", "address": "10.0.0.50"}).status_code == 200
    assert client.put("/api/admin/dns/manual", json={"name": "bad name", "address": "10.0.0.50"}).status_code == 422
    assert any(x["name"] == "nas.lab.test" and x["source"] == "manual" for x in client.get("/api/admin/dns").json()["records"])
    out = client.post("/api/admin/dns/enable").json()
    assert out["queued"] and out["enabled"] and stack[-1] == ("dns", "enable", {"address": "10.0.0.2"})
    assert (dns.folder() / "hosts").exists() and (dns.folder() / "Corefile").exists()      # in place before the service starts
    assert client.post("/api/admin/dns/disable").json()["enabled"] is False and stack[-1][1] == "disable"
    assert client.delete("/api/admin/dns/manual/nas.lab.test").status_code == 200


def test_enable_needs_an_address_and_the_agent(client, stack, monkeypatch):
    _admin_session(client)
    assert client.post("/api/admin/dns/enable").status_code == 422
    client.put("/api/admin/dns/settings", json={"address": "10.0.0.2", "upstream": []})
    monkeypatch.setattr(update, "agent_installed", lambda: False)
    assert client.post("/api/admin/dns/enable").status_code == 409


def test_the_wiring():
    compose = (ROOT / "container" / "compose.yaml").read_text(encoding="utf-8")
    assert "labape-dns:" in compose and "profiles: [dns]" in compose and "LABAPE_DNS_BIND:-127.0.0.1" in compose and ":53:5353/udp" in compose
    agent = (ROOT / "deploy" / "update-agent" / "labape-update.sh").read_text(encoding="utf-8")
    assert '"$ACTION" = dns' in agent and "LABAPE_DNS_BIND" in agent and "--profile dns" in agent
    assert "internaldns.tick" in (ROOT / "app" / "labape" / "engine" / "runner.py").read_text(encoding="utf-8")


def test_ad_domains_are_forwarded_to_their_domain_controllers(db_reset, stack, monkeypatch):
    from labape import remote
    from labape.engine import vmaccess
    inv = {"all": {"hosts": {"dc1": {"ansible_host": "10.0.0.5"}, "dc2": {}, "app1": {"ansible_host": "10.0.0.9"}},
                   "children": {"domain_controller": {"hosts": {"dc1": None, "dc2": None}}}}}
    monkeypatch.setattr(vmaccess, "_inventory", lambda db, env: inv)
    monkeypatch.setattr(remote, "domain_names", lambda db, env: ("CORP", "Corp.Lab.Test"))
    dns._scan_cache = None
    with session_factory()() as db:
        _vm(db)                                     # lab9 (deployed) and old (destroyed); dc2's address comes from its allocation
        db.add(IpAllocation(network_id=1, address="10.0.0.7", environment_id=db.query(Environment).filter_by(name="lab9").one().id, vm_name="dc2"))
        db.commit()
        zones = dns.ad_zones(db, fresh=True)
        assert zones == [{"domain": "corp.lab.test", "servers": ["10.0.0.5", "10.0.0.7"], "environment": "lab9"}]
        dns.save(db, {"enabled": True, "address": "10.0.0.2", "upstream": ["9.9.9.9"], "manual": [], "forward_ad": True})
        dns.sync(db, fresh=True)
        core = (dns.folder() / "Corefile").read_text()
        assert core.index("corp.lab.test:5353") < core.index(".:5353 {") and "forward . 10.0.0.5 10.0.0.7" in core
        assert core.split(".:5353 {")[0].count("hosts /dns/hosts") == 1        # the zone block carries the stack's records too
        dns.save(db, {**dns.config(db), "forward_ad": False})
        dns.sync(db, fresh=True)
        assert "corp.lab.test" not in (dns.folder() / "Corefile").read_text()
    dns._scan_cache = None


def test_no_domain_controller_address_no_zone(db_reset, stack, monkeypatch):
    from labape import remote
    from labape.engine import vmaccess
    monkeypatch.setattr(vmaccess, "_inventory", lambda db, env: {"all": {"hosts": {"dc1": {}}, "children": {"domain_controller": {"hosts": {"dc1": None}}}}})
    monkeypatch.setattr(remote, "domain_names", lambda db, env: ("", "corp.lab.test"))
    with session_factory()() as db:
        _vm(db)
        assert dns.ad_zones(db, fresh=True) == []
    dns._scan_cache = None


def test_the_api_reports_the_forwarding(client, stack):
    _admin_session(client)
    r = client.put("/api/admin/dns/settings", json={"address": "10.0.0.2", "upstream": [], "forward_ad": False}).json()
    assert r["forward_ad"] is False and r["ad_zones"] == []


def test_a_dhcp_vm_is_answered_at_the_address_found_for_it(db_reset, stack, monkeypatch):
    from labape import remote
    from labape.engine import vmaccess
    inv = {"all": {"hosts": {"web1": {"ansible_host": "10.0.0.9"}, "web2": {}, "web3": {"ansible_host": "web3.corp.example"}}}}
    monkeypatch.setattr(vmaccess, "_inventory", lambda db, env: inv)
    monkeypatch.setattr(remote, "domain_names", lambda db, env: ("", ""))
    dns._scan_cache = None
    with session_factory()() as db:
        _vm(db)
        dns.save(db, {"enabled": True, "address": "10.0.0.2", "upstream": [], "manual": [], "forward_ad": False})
        recs = {r["name"]: r for r in dns.records(db, fresh=True)}
        name = next(n for n in recs if n.startswith("web1.lab9."))
        assert recs[name]["address"] == "10.0.0.9" and recs[name]["source"] == "environment"
        assert not any(n.startswith(("web2.", "web3.")) for n in recs)         # nothing found yet, or a name and not an address
    dns._scan_cache = None


def test_probe_reads_a_resolvers_answer():
    import socket
    import struct
    import threading
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]

    def serve(answers):
        data, addr = srv.recvfrom(512)
        srv.sendto(data[:2] + struct.pack(">HHHHH", 0x8180, 1, answers, 0, 0) + data[12:], addr)

    t = threading.Thread(target=serve, args=(1,))
    t.start()
    import labape.internaldns as m
    real = socket.socket.sendto
    # the probe talks to port 53: point it at the test server
    socket.socket.sendto = lambda self, d, a: real(self, d, (a[0], port if a[1] == 53 else a[1]))
    try:
        assert m.probe("127.0.0.1", "lab.example.test")["ok"] is True
        t = threading.Thread(target=serve, args=(0,))
        t.start()
        r = m.probe("127.0.0.1", "lab.example.test")
        assert r["ok"] is False and "0 answers" in r["error"]
        t.join()
        assert m.probe("127.0.0.1", "lab.example.test", timeout=0.3)["ok"] is False      # nobody answers
    finally:
        socket.socket.sendto = real
        srv.close()
    t.join()

"""Rotation retries back off, and a rotation waits while the environment's VMs are off (2026-12-15)."""
import datetime as dt

from labape.db import session_factory
from labape.engine import rotation
from labape.models import Environment, HostStats, Job, KvmHost, SecretPolicy, utcnow


def _env_policy(db, state):
    db.merge(KvmHost(id=1, name="kvm1", libvirt_uri="qemu:///system", vm_storage_path="/v", template_storage_path="/t",
                     bridge="br1", concurrency_limit=2, enabled=True))
    e = Environment(name="rotlab", kvm_host_id=1, created_by="t", status="deployed",
                    spec={"host_groups": [{"name": "app", "os": "windows_server_2022", "roles": ["windows_server"], "count": 1, "names": ["app1"]}]})
    db.add(e)
    db.commit()
    db.merge(HostStats(kvm_host_id=1, collected_at=utcnow(), stats={"vms": [{"name": "app1", "state": state, "online": state == "running"}]}))
    p = SecretPolicy(name=f"env.{e.id}.windows_admin", kind="windows_admin", label="rotlab: Windows Administrator", secret_class="x",
                     interval_hours=168, needs_restart=False, params={"environment_id": e.id}, notes="", status="ok",
                     next_due_at=utcnow() - dt.timedelta(hours=1))
    db.add(p)
    db.commit()
    return e, p


def test_the_delay_doubles_to_a_day_and_a_success_resets_it(db_reset):
    with session_factory()() as db:
        _, p = _env_policy(db, "running")
        hours = [rotation.retry_delay(p).total_seconds() / 3600 for _ in range(8)]
        assert hours == [1, 2, 4, 8, 16, 24, 24, 24] and p.params["fails"] == 8 and p.params["environment_id"] == p.params["environment_id"]
        rotation._succeeded(p)
        assert "fails" not in p.params and "environment_id" in p.params
        assert rotation.retry_delay(p).total_seconds() == 3600


def test_nothing_is_queued_while_the_vms_are_off(db_reset):
    with session_factory()() as db:
        e, p = _env_policy(db, "shut off")
        assert rotation.env_vms_off(db, p) is True
        assert rotation.schedule(db) == [] and db.query(Job).filter_by(type="secret.rotate").count() == 0
        assert "VMs are off" in db.get(SecretPolicy, p.id).last_error
        db.merge(HostStats(kvm_host_id=1, collected_at=utcnow(), stats={"vms": [{"name": "app1", "state": "running", "online": True}]}))
        db.commit()
        assert rotation.env_vms_off(db, p) is False
        assert len(rotation.schedule(db)) == 1                     # on again: it is queued


def test_old_or_missing_stats_mean_try(db_reset):
    with session_factory()() as db:
        _, p = _env_policy(db, "shut off")
        db.merge(HostStats(kvm_host_id=1, collected_at=utcnow() - dt.timedelta(hours=1), stats={"vms": []}))
        db.commit()
        assert rotation.env_vms_off(db, p) is False
        db.query(HostStats).delete()
        db.commit()
        assert rotation.env_vms_off(db, p) is False


def test_a_deleted_account_is_not_rotated(db_reset):
    with session_factory()() as db:
        e, _ = _env_policy(db, "running")
        e.spec = {**e.spec, "accounts": [{"name": "kept", "kind": "local"}]}
        db.add_all([SecretPolicy(name=f"env.{e.id}.account.{n}", kind="env_account", label=f"rotlab: account {n}", secret_class="x",
                                 interval_hours=168, needs_restart=False, params={"environment_id": e.id, "account": n}, notes="",
                                 status="ok", next_due_at=utcnow() - dt.timedelta(hours=1)) for n in ("kept", "gone")])
        db.commit()
        due = {p.name.rsplit(".", 1)[-1] for p in rotation.due(db) if p.kind == "env_account"}
        assert due == {"kept"}


def test_a_refusal_is_looked_at_twice_before_it_counts(db_reset, monkeypatch):
    """A domain controller that is still starting refuses every password for a while: one retry before 'refused'."""
    from labape.engine import secret_health as H
    from labape.engine import vmaccess
    answers = []

    def fake_ansible(inv, pattern, module, args, *a, **kw):
        out = vmaccess.Outcome()
        out.errors = {}
        state = answers.pop(0)
        out["dc1"] = "ok" if state == "ok" else "unreachable"
        if state != "ok":
            out.errors["dc1"] = "basic: the specified credentials were rejected by the server"
        return out

    monkeypatch.setattr(vmaccess, "_ansible", fake_ansible)
    monkeypatch.setattr(vmaccess, "_inventory", lambda db, env: {"all": {"hosts": {"dc1": {"ansible_password": "x"}}}})
    monkeypatch.setattr(vmaccess, "env_targets", lambda env, inv, kind: ["dc1"])
    monkeypatch.setattr(vmaccess, "remote_env", lambda env: False)
    monkeypatch.setattr(H, "RECHECK_SECONDS", 0.01)
    with session_factory()() as db:
        e, p = _env_policy(db, "running")
        check = H._env_password("domain_admin")
        answers[:] = ["rejected", "ok"]
        assert "accept" in check(db, p) and not answers                      # starting up: refused once, then fine
        answers[:] = ["rejected", "rejected"]
        try:
            check(db, p)
            raise AssertionError("a refusal that stays should raise")
        except H.CheckError as exc:
            assert "refuse the stored password" in str(exc) and not answers


def test_a_held_back_rotation_shows_as_waiting_and_clears(db_reset, client):
    from test_api import _admin_session
    _admin_session(client)
    with session_factory()() as db:
        e, p = _env_policy(db, "shut off")
        assert rotation.schedule(db) == []
        assert rotation.shown_status(db.get(SecretPolicy, p.id)) == "waiting"
        pid = p.id
    row = next(x for x in client.get("/api/admin/secrets").json()["policies"] if x["id"] == pid)
    assert row["status"] == "waiting" and "VMs are off" in row["last_error"]
    with session_factory()() as db:
        db.merge(HostStats(kvm_host_id=1, collected_at=utcnow(), stats={"vms": [{"name": "app1", "state": "running", "online": True}]}))
        db.commit()
        rotation.schedule(db)                                    # the VMs are on: the note goes (and the rotation is queued)
        assert db.get(SecretPolicy, pid).last_error == ""
        assert rotation.shown_status(db.get(SecretPolicy, pid)) == "ok"

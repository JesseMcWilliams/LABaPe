"""A failed rotation, power or account job doesn't fail the environment; a failed deploy or destroy does (2026-12-15)."""
import datetime as dt

import pytest

from labape.db import session_factory
from labape.engine.runner import STATUS_JOBS, _finish, recover_stale
from labape.models import Environment, Job, KvmHost, utcnow


def _env(db):
    db.merge(KvmHost(id=1, name="kvm1", libvirt_uri="qemu:///system", vm_storage_path="/v", template_storage_path="/t",
                     bridge="br1", concurrency_limit=2, enabled=True))
    e = Environment(name="statlab", kvm_host_id=1, created_by="t", status="deployed", spec={})
    db.add(e)
    db.commit()
    return e


@pytest.mark.parametrize("job_type", ["secret.rotate", "environment.power", "environment.accounts", "environment.add_hosts"])
def test_other_jobs_leave_the_status(db_reset, job_type):
    with session_factory()() as db:
        e = _env(db)
        job = Job(type=job_type, environment_id=e.id, requested_by="t", state="running")
        db.add(job)
        db.commit()
        _finish(db, job, e, 1)
        assert db.get(Job, job.id).state == "failed" and db.get(Environment, e.id).status == "deployed"


@pytest.mark.parametrize("job_type", list(STATUS_JOBS))
def test_a_failed_deploy_or_destroy_fails_the_environment(db_reset, job_type):
    with session_factory()() as db:
        e = _env(db)
        job = Job(type=job_type, environment_id=e.id, requested_by="t", state="running")
        db.add(job)
        db.commit()
        _finish(db, job, e, 1)
        assert db.get(Environment, e.id).status == "failed"


def test_a_stale_rotation_leaves_the_status_a_stale_deploy_does_not(db_reset):
    old = utcnow() - dt.timedelta(hours=3)
    with session_factory()() as db:
        e = _env(db)
        rot = Job(type="secret.rotate", environment_id=e.id, requested_by="t", state="running", heartbeat_at=old)
        db.add(rot)
        db.commit()
        recover_stale(db)
        assert db.get(Job, rot.id).state == "failed" and db.get(Environment, e.id).status == "deployed"
        dep = Job(type="environment.deploy", environment_id=e.id, requested_by="t", state="running", heartbeat_at=old)
        db.add(dep)
        db.commit()
        recover_stale(db)
        assert db.get(Environment, e.id).status == "failed"


def test_environments_marked_failed_by_the_old_rule_are_put_back(db_reset):
    from labape.engine.runner import repair_failed_status
    with session_factory()() as db:
        ok = _env(db)
        ok.status = "failed"                                    # its deploy succeeded; a rotation had failed it
        db.add(Job(type="environment.deploy", environment_id=ok.id, requested_by="t", state="succeeded"))
        db.add(Job(type="secret.rotate", environment_id=ok.id, requested_by="t", state="failed"))
        bad = Environment(name="reallybad", kvm_host_id=1, created_by="t", status="failed", spec={})
        db.add(bad)
        db.commit()
        db.add(Job(type="environment.deploy", environment_id=bad.id, requested_by="t", state="failed"))
        gone = Environment(name="wasdestroyed", kvm_host_id=1, created_by="t", status="failed", spec={})
        db.add(gone)
        db.commit()
        db.add_all([Job(type="environment.deploy", environment_id=gone.id, requested_by="t", state="succeeded"),
                    Job(type="environment.destroy", environment_id=gone.id, requested_by="t", state="failed")])
        db.commit()
        assert repair_failed_status(db) == 1
        status = {e.name: e.status for e in db.query(Environment)}
        assert status == {"statlab": "deployed", "reallybad": "failed", "wasdestroyed": "failed"}

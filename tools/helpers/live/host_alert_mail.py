"""Set a host's alert mail server (design §93) and print the result.

Usage: host_alert_mail.py <host id> <host:port | ''>
Signs in as labape-admin, reads the host, saves it with the new server (which queues the host's setup job for
Prereq.AlertMail only), waits for that job and prints its log's last lines.
"""
import sys
import time

from oidc_login import LABAPE, job_log, login

c = login("labape-admin")
hid, server = sys.argv[1], sys.argv[2]
h = c.get(f"{LABAPE}/api/hosts/{hid}").json()
body = {k: v for k, v in h.items() if k in (
    "name", "libvirt_uri", "vm_storage_path", "template_storage_path", "bridge", "concurrency_limit", "enabled",
    "ssh_address", "ssh_port", "ssh_user", "is_primary", "files_from_share", "role", "stack_url", "files_path",
    "disk_free_pct", "heartbeat")} | {"alert_mail": server}
r = c.put(f"{LABAPE}/api/hosts/{hid}", json=body)
print("save:", r.status_code, r.text[:200] if r.status_code != 200 else r.json()["alert_mail"])
time.sleep(5)
jobs = c.get(f"{LABAPE}/api/jobs", params={"type": "host.setup", "limit": 3}).json()
rows = jobs.get("items", jobs) if isinstance(jobs, dict) else jobs
jid = rows[0]["id"]
for _ in range(60):
    j = c.get(f"{LABAPE}/api/jobs/{jid}").json()
    if j["state"] in ("succeeded", "failed", "canceled"):
        break
    time.sleep(5)
print("job", jid, j["state"])
print("\n".join(job_log(c, jid).splitlines()[-8:]))

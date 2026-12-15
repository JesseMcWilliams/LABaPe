"""Rotate one secret policy now and show the job's labape: lines.

Usage: rotate_policy.py <policy id>
"""
import sys
import time

from oidc_login import LABAPE, job_log, login

c = login("labape-admin")
r = c.post(f"{LABAPE}/api/admin/secrets/{sys.argv[1]}/rotate")
print("rotate:", r.status_code, r.text[:200])
job = r.json().get("job_id")
while job and (j := c.get(f"{LABAPE}/api/jobs/{job}").json())["state"] in ("queued", "running"):
    time.sleep(8)
if job:
    print("job", job, j["state"])
    print("\n".join(ln for ln in job_log(c, job).splitlines() if ln.startswith(("labape:", "fatal", "ERROR", "TASK")) or "msg" in ln)[-1800:])

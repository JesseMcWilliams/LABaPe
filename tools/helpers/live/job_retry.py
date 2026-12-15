"""Retry a failed job and wait for it.

Usage: job_retry.py <job id>
Signs in as labape-admin, retries the job, prints the new job's state and the last lines of its log.
"""
import sys
import time

from oidc_login import LABAPE, job_log, login

c = login("labape-admin")
r = c.post(f"{LABAPE}/api/jobs/{sys.argv[1]}/retry")
print("retry:", r.status_code, r.text[:160])
if r.status_code != 200:
    sys.exit(1)
jid = r.json().get("job_id") or r.json().get("id")
for _ in range(90):
    j = c.get(f"{LABAPE}/api/jobs/{jid}").json()
    if j["state"] in ("succeeded", "failed", "canceled"):
        break
    time.sleep(4)
print("job", jid, j["state"])
print("\n".join(job_log(c, jid).splitlines()[-6:]))

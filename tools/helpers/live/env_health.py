"""An environment's state, VMs, recent jobs by type and the alerts and notifications that mention it.

Usage: env_health.py <environment id>
"""
import collections
import json
import sys

from oidc_login import LABAPE, login

c = login("labape-admin")
env = sys.argv[1]
e = c.get(f"{LABAPE}/api/environments/{env}").json()
print({k: e.get(k) for k in ("name", "status", "expires_at", "lease_state", "addresses")})
r = c.get(f"{LABAPE}/api/environments/{env}/vms")
print("vms:", r.status_code, json.dumps(r.json())[:900] if r.status_code == 200 else r.text[:200])
jobs = [j for j in c.get(f"{LABAPE}/api/jobs").json() if j.get("environment_id") == int(env)]
print("jobs by type/state:", dict(collections.Counter((j["type"], j["state"]) for j in jobs)))
last = sorted((j for j in jobs if not j["type"].startswith("secret.rotate")), key=lambda j: j["id"])[-5:]
print("last non-rotate jobs:", [(j["id"], j["type"], j["state"], j.get("finished_at")) for j in last])
for path in ("/api/notifications/log?limit=200", "/api/admin/alerts", "/api/dashboard"):
    r = c.get(f"{LABAPE}{path}")
    txt = r.text if r.status_code == 200 else ""
    hits = [ln for ln in txt.replace("},", "}\n").splitlines() if "lab2" in ln or "l2dc1" in ln or "l2lin1" in ln or "l2win1" in ln]
    print(path, r.status_code, len(hits), "mention(s)")
    for ln in hits[:6]:
        print("   ", ln[:300])

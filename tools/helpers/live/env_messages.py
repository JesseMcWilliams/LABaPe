"""An environment's rotation policies with their last error, and the notification log lines that mention it.

Usage: env_messages.py <environment id> <name fragment>
"""
import sys

from oidc_login import LABAPE, login

c = login("labape-admin")
env, frag = sys.argv[1:3]
for p in c.get(f"{LABAPE}/api/environments/{env}/rotation").json()["policies"]:
    print(p["kind"], p["status"], "last ok", p["last_rotated_at"], "|", (p.get("last_error") or "")[:300])
for path in ("/api/notifications/deliveries?limit=300", "/api/notifications/log", "/api/notifications/events?limit=300"):
    r = c.get(f"{LABAPE}{path}")
    print(path, r.status_code)
    if r.status_code == 200:
        rows = r.json() if isinstance(r.json(), list) else r.json().get("items", r.json().get("rows", []))
        hits = [x for x in rows if frag in str(x)]
        print(len(hits), "of", len(rows), "mention", frag)
        for x in hits[:8]:
            print("  ", str(x)[:300])

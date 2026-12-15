"""For each environment that is 'failed': its latest deploy/destroy job and the latest job of any other type.

Usage: env_last_jobs.py
"""
from oidc_login import LABAPE, login

c = login("labape-admin")
jobs = c.get(f"{LABAPE}/api/jobs").json()
for e in c.get(f"{LABAPE}/api/environments").json():
    if e["status"] != "failed":
        continue
    mine = sorted((j for j in jobs if j.get("environment_id") == e["id"]), key=lambda j: j["id"])
    struct = [j for j in mine if j["type"] in ("environment.deploy", "environment.destroy")]
    print(e["id"], e["name"], "| last deploy/destroy:", [(j["id"], j["type"][12:], j["state"]) for j in struct[-2:]],
          "| last other:", [(j["id"], j["type"], j["state"]) for j in mine if j not in struct][-2:])

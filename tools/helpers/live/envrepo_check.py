"""Environment definitions in Forgejo (design §90): make a draft, read its Source, change it, delete it.

Usage: envrepo_check.py <os key> <template>
Needs `ctl.sh envrepo` to have run (Admin -> Forgejo). A draft is never deployed, so nothing starts.
"""
import sys
import time

from oidc_login import LABAPE, login

os_key, template = sys.argv[1:3]
c = login("labape-admin")
host = next(h["id"] for h in c.get(f"{LABAPE}/api/hosts").json() if h["enabled"])
group = {"name": "src", "count": 1, "os": os_key, "roles": ["linux_server"], "image_source": "packer_template",
         "template": template, "cpu_count": 1, "memory_mb": 1024, "disk_gb": 20, "windows_core": False,
         "addressing": "static", "names": ["srcvm"], "services": [], "applications": [], "packages": []}
r = c.post(f"{LABAPE}/api/environments", json={"name": "zzsrc", "kvm_host_id": host, "host_groups": [group], "draft": True})
print("draft:", r.status_code, r.text[:200] if r.status_code >= 300 else "")
env = r.json()["environment"]["id"]
time.sleep(2)
print("source:", c.get(f"{LABAPE}/api/environments/{env}/source").json())
group["memory_mb"] = 2048
r = c.put(f"{LABAPE}/api/environments/{env}/draft", json={"name": "zzsrc", "kvm_host_id": host, "host_groups": [group], "draft": True})
print("changed:", r.status_code)
time.sleep(2)
print("source:", c.get(f"{LABAPE}/api/environments/{env}/source").json().get("last"))
r = c.delete(f"{LABAPE}/api/environments/{env}")
print("deleted:", r.status_code, r.text[:200])

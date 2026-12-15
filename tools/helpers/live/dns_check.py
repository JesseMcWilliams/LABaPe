"""The internal DNS (design §92): set the address, add a manual record, start the resolver and wait for it.

Usage: dns_check.py <stack address> [stop]
Queries are made afterwards on the lab host (dig or nslookup against the address).
"""
import sys
import time

from oidc_login import LABAPE, login

c = login("labape-admin")
if sys.argv[2:3] == ["stop"]:
    print("disable:", c.post(f"{LABAPE}/api/admin/dns/disable").status_code)
    c.delete(f"{LABAPE}/api/admin/dns/manual/zznas.jlm.abq")
    raise SystemExit
print("settings:", c.put(f"{LABAPE}/api/admin/dns/settings", json={"address": sys.argv[1], "upstream": []}).status_code)
print("manual:", c.put(f"{LABAPE}/api/admin/dns/manual", json={"name": "zznas.jlm.abq", "address": "10.9.8.7", "note": "test"}).status_code)
print("enable:", c.post(f"{LABAPE}/api/admin/dns/enable").status_code)
for _ in range(30):
    time.sleep(4)
    st = c.get(f"{LABAPE}/api/admin/dns").json()["state"]
    if st and st.get("running"):
        break
print("state:", st)
print("records:", [(r["name"], r["address"], r["source"]) for r in c.get(f"{LABAPE}/api/admin/dns").json()["records"]])

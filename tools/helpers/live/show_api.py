"""GET an admin API path and print the JSON (trimmed).

Usage: show_api.py <path> [max chars]
"""
import json
import sys

from oidc_login import LABAPE, login

r = login("labape-admin").get(f"{LABAPE}{sys.argv[1]}")
print(r.status_code)
print(json.dumps(r.json(), indent=1)[: int(sys.argv[2]) if len(sys.argv) > 2 else 3000])

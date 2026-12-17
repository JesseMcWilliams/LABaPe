"""Call an admin API path and print the status and JSON (trimmed).

Usage: api_call.py <GET|POST|PUT|DELETE> <path> [json body] [max chars]
"""
import json
import sys

from oidc_login import LABAPE, login

method, path = sys.argv[1].upper(), sys.argv[2]
body = json.loads(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] else None
r = login("labape-admin").request(method, f"{LABAPE}{path}", json=body)
print(r.status_code)
try:
    print(json.dumps(r.json(), indent=1)[: int(sys.argv[4]) if len(sys.argv) > 4 else 3000])
except ValueError:
    print(r.text[:500])

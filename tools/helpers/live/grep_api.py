"""GET admin API paths and print the lines that mention a word.

Usage: grep_api.py <word> <path> [<path> ...]
"""
import json
import sys

from oidc_login import LABAPE, login

c = login("labape-admin")
word = sys.argv[1]
for path in sys.argv[2:]:
    r = c.get(f"{LABAPE}{path}")
    print(path, r.status_code, len(r.text), "bytes")
    if r.status_code != 200:
        continue
    data = r.json()
    flat = json.dumps(data, indent=1).splitlines()
    for i, ln in enumerate(flat):
        if word in ln:
            print("  ", " ".join(x.strip() for x in flat[max(0, i - 3):i + 3])[:420])

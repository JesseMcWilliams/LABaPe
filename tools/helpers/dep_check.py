#!/usr/bin/env python3
"""Check that LABaPe's packages are the latest and have no known vulnerabilities. Part of a release (release.sh).

Usage: python tools/helpers/dep_check.py [--json]

What it reads (the locked lists, so it checks what really ships):
  - Python: container/requirements.txt (every package of the worker image, pinned);
  - web (npm): web/package-lock.json (every package, build-only ones too).
What it checks, against live registries:
  1. Latest version: PyPI's and the npm registry's newest release. A *direct* dependency (container/requirements.in,
     app/pyproject.toml, web/package.json) that is behind **fails**; an indirect one is listed as a note, because
     its parent decides the version (re-lock with tools/helpers/lock-python.sh --upgrade or `npm update` to move it).
  2. Known vulnerabilities: OSV (api.osv.dev, which merges PyPI advisories, GitHub advisories and the npm database)
     for every locked package and version. Any advisory **fails**.
A deliberate hold goes in tools/helpers/dep_check.allow.json, with a reason: {"outdated": {"name": "why"},
"vulns": {"GHSA-xxxx": "why"}}. Held items are still printed.
Not covered (they have no registry this script can ask): the Debian packages, the engine tools (OpenTofu, Packer, ...),
Ansible collections, OpenTofu providers and the third-party container images in Claude_Docs/Reference_SBOM.md. Look
at those by hand at a release.
Exit: 0 clean, 1 something to fix, 2 a registry couldn't be reached (the answer is unknown; never treated as clean).
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOW = Path(__file__).with_name("dep_check.allow.json")
UA = {"User-Agent": "labape-dep-check", "Accept": "application/json"}


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def vkey(v: str):
    try:
        from packaging.version import Version
        return (0, Version(v))
    except Exception:
        return (1, tuple(int(x) for x in re.findall(r"\d+", v)))


def get(url: str, data: dict | None = None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={**UA, **({"Content-Type": "application/json"} if body else {})})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
    return None


def python_packages():
    text = (ROOT / "container" / "requirements.txt").read_text(encoding="utf-8")
    locked = {norm(m.group(1)): m.group(2) for m in re.finditer(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)", text, re.M)}
    direct = set()
    for line in (ROOT / "container" / "requirements.in").read_text(encoding="utf-8").splitlines():
        m = re.match(r"([A-Za-z0-9_.\-]+)", line.strip())
        if m and not line.strip().startswith("#"):
            direct.add(norm(m.group(1)))
    pyproject = (ROOT / "app" / "pyproject.toml").read_text(encoding="utf-8")
    direct |= {norm(n) for n in re.findall(r'^\s+"([A-Za-z0-9_.\-]+)(?:\[[a-z]+\])?[<>=!~]', pyproject, re.M)}
    return locked, direct


def npm_packages():
    lock = json.loads((ROOT / "web" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    root = lock[""]
    direct = set(root.get("dependencies", {})) | set(root.get("devDependencies", {}))
    versions = {}
    for key, v in lock.items():
        if key and "node_modules/" in key and v.get("version"):
            versions.setdefault(key.rsplit("node_modules/", 1)[1], set()).add(v["version"])
    return versions, direct


def latest_pypi(name: str):
    d = get(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json")
    return d["info"]["version"] if d else None


def latest_npm(name: str):
    d = get(f"https://registry.npmjs.org/{name.replace('/', '%2F')}/latest")
    return d["version"] if d else None


def osv(queries):
    """queries: [(ecosystem, name, version)] -> {query: [advisory ids]}"""
    out = {}
    for i in range(0, len(queries), 500):
        chunk = queries[i:i + 500]
        res = get("https://api.osv.dev/v1/querybatch",
                  {"queries": [{"package": {"name": n, "ecosystem": e}, "version": v} for e, n, v in chunk]})
        for q, r in zip(chunk, res["results"]):
            ids = [v["id"] for v in r.get("vulns", [])]
            if ids:
                out[q] = ids
    return out


def main() -> int:
    as_json = "--json" in sys.argv
    allow = json.loads(ALLOW.read_text(encoding="utf-8")) if ALLOW.exists() else {}
    held_out, held_vuln = allow.get("outdated", {}), allow.get("vulns", {})
    py, py_direct = python_packages()
    npm, npm_direct = npm_packages()
    try:
        with cf.ThreadPoolExecutor(16) as ex:
            py_latest = dict(zip(py, ex.map(latest_pypi, py)))
            npm_latest = dict(zip(npm, ex.map(latest_npm, npm)))
        queries = [("PyPI", n, v) for n, v in py.items()] + [("npm", n, v) for n, vs in npm.items() for v in vs]
        vulns = osv(queries)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"dep_check: a registry couldn't be reached ({e}); the answer is unknown", file=sys.stderr)
        return 2

    problems, notes, held = [], [], []

    def outdated(kind, name, have, latest, direct):
        if not latest or vkey(have) >= vkey(latest):
            return
        line = f"{kind} {name} {have} -> {latest}" + ("" if direct else " (indirect)")
        if name in held_out:
            held.append(f"{line}  held: {held_out[name]}")
        elif direct:
            problems.append("outdated: " + line)
        else:
            notes.append("behind: " + line)

    for n, v in sorted(py.items()):
        outdated("python", n, v, py_latest.get(n), n in py_direct)
    for n, vs in sorted(npm.items()):
        for v in sorted(vs):
            outdated("npm", n, v, npm_latest.get(n), n in npm_direct)
    seen = {}
    for (eco, n, v), ids in sorted(vulns.items()):
        for i in ids:
            line = f"{eco} {n} {v}: {i} https://osv.dev/{i}"
            if i in held_vuln:
                held.append(f"{line}  held: {held_vuln[i]}")
            else:
                seen[line] = 1
    problems += ["vulnerable: " + line for line in seen]

    if as_json:
        print(json.dumps({"problems": problems, "notes": notes, "held": held}, indent=1))
    else:
        print(f"dep_check: {len(py)} Python and {sum(len(v) for v in npm.values())} npm packages checked")
        for title, items in (("Fix before releasing", problems), ("Held on purpose", held), ("Indirect, behind the newest (their parent decides)", notes)):
            if items:
                print(f"\n{title}:")
                print("\n".join("  " + i for i in items))
        print("\ndep_check: " + ("FAILED" if problems else "clean"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

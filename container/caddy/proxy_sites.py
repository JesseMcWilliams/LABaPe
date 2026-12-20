#!/usr/bin/env python3
"""Admin -> Web proxy (design §88): extra sites in front of Caddy, written as snippets and checked before they go live.

    proxy_sites.py apply REQUEST_JSON   the update agent's request (action webproxy): `entries`, the whole wanted list
    proxy_sites.py refresh              read what Caddy serves and the certificate; change nothing

Runs on the host as the service user, in the stack's checkout (`container/`). Every extra site is one file,
`caddy/sites.d/<name>.caddy`, made from a fixed template out of validated fields (a name, an upstream, who may see it):
no free text ever reaches the Caddyfile. The Caddyfile imports `sites.d/*.caddy`. A name also joins the web certificate
(`sites.d/extra-names.txt`, read by web-tls.sh). The new set is checked with `caddy validate` before Caddy reloads; if
it fails, the previous set is put back. Writes `update/webproxy.json` (what the page shows). Standard library only.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = HERE.parent
SITES = HERE / "sites.d"
PREV = HERE / "sites.d.prev"
STATE = C / "update" / "webproxy.json"
HEADER = "# Written by container/caddy/proxy_sites.py (Admin -> Web proxy). Don't edit: changes are replaced.\n"
NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")
UPSTREAM_RE = re.compile(r"^(?:(https?)://)?([A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?):([0-9]{1,5})$")
MAX_ENTRIES = 50
AUTHS = ("none", "admin")


class Refused(ValueError):
    pass


def env(key: str) -> str:
    try:
        for line in (C / ".env").read_text(encoding="utf-8").splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def reserved() -> set[str]:
    """The stack's own names: a site may not take one over."""
    names = {env("LABAPE_HOSTNAME").lower(), env("LABAPE_FORGEJO_HOSTNAME").lower(), env("LABAPE_MAILBOX_HOSTNAME").lower(), "localhost"}
    names |= {n.strip().lower() for n in env("LABAPE_ALT_NAMES").split(",") if n.strip()}
    return {n for n in names if n}


def validate(e: dict, taken: set[str]) -> dict:
    """One entry, normalised; Refused with the reason when it isn't acceptable."""
    name = str(e.get("name", "")).strip().lower()
    if not NAME_RE.match(name) or re.fullmatch(r"[0-9.]+", name):
        raise Refused(f"{name!r} isn't a host name (letters, digits and hyphens, dots between labels; not an address)")
    if name in taken:
        raise Refused(f"{name} is one of the stack's own names")
    m = UPSTREAM_RE.match(str(e.get("upstream", "")).strip())
    if not m or not 1 <= int(m.group(4)) <= 65535:
        raise Refused("the upstream is host:port, optionally http:// or https:// in front (for example http://wiki.lab:8080)")
    scheme = m.group(1) or "http"
    auth = str(e.get("auth", "none"))
    if auth not in AUTHS:
        raise Refused(f"auth is one of {', '.join(AUTHS)}")
    insecure = bool(e.get("insecure", False))
    if insecure and scheme != "https":
        raise Refused("'don't verify the upstream's certificate' only applies to an https upstream")
    return {"name": name, "upstream": f"{scheme}://{m.group(2)}:{int(m.group(4))}", "auth": auth, "insecure": insecure,
            "note": str(e.get("note", ""))[:200]}


def validate_all(entries: list) -> list[dict]:
    if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
        raise Refused(f"entries is a list of at most {MAX_ENTRIES}")
    taken, out = reserved(), []
    for e in entries:
        v = validate(e, taken)
        taken.add(v["name"])                       # twice in one request is a clash too
        out.append(v)
    return out


def render(e: dict) -> str:
    lines = [HEADER.rstrip("\n"), f"{e['name']} {{", "\timport labape_tls", "\tencode gzip"]
    if e.get("note"):
        lines.insert(1, "# " + re.sub(r"[^A-Za-z0-9 .,:_/-]", "", e["note"]))
    if e["auth"] == "admin":
        lines += ["\t# Signed-in admins only (the same check as the stack's mail page).",
                  "\tforward_auth labape-api:8000 {", "\t\turi /api/mail/auth", "\t\theader_up -X-LABaPe-Local", "\t}"]
    lines.append(f"\treverse_proxy {e['upstream']} {{")
    lines.append("\t\tflush_interval -1")
    if e["insecure"]:
        lines += ["\t\ttransport http {", "\t\t\ttls_insecure_skip_verify", "\t\t}"]
    lines += ["\t}", "}", ""]
    return "\n".join(lines)


def compose() -> list[str]:
    return ["docker", "compose"] if shutil.which("docker") else ["podman", "compose"]


def run(args: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=C, capture_output=True, text=True, timeout=kw.pop("timeout", 180), **kw)


def write_set(entries: list[dict]) -> None:
    SITES.mkdir(exist_ok=True)
    for f in SITES.glob("*.caddy"):
        f.unlink()
    for e in entries:
        (SITES / f"{e['name']}.caddy").write_text(render(e), encoding="utf-8")
    (SITES / "extra-names.txt").write_text("".join(e["name"] + "\n" for e in entries), encoding="utf-8")


def snapshot() -> None:
    if PREV.exists():
        shutil.rmtree(PREV)
    shutil.copytree(SITES, PREV) if SITES.exists() else PREV.mkdir()


def restore() -> None:
    for f in SITES.glob("*"):
        if f.is_file() and f.name != ".gitignore":
            f.unlink()
    for f in PREV.glob("*"):
        if f.is_file():
            shutil.copy2(f, SITES / f.name)


def cert_names() -> bool:
    """Renew the web certificate when its names changed (only the Caddyfile.names variant has one)."""
    if env("LABAPE_CADDYFILE") != "Caddyfile.names":
        return True
    r = run(["bash", str(HERE / "web-tls.sh"), "renew"])
    if r.returncode != 0:
        print((r.stderr or r.stdout).strip()[-300:], file=sys.stderr)
    return r.returncode == 0


def validate_caddy() -> tuple[bool, str]:
    r = run(compose() + ["exec", "-T", "caddy", "caddy", "validate", "--config", "/etc/caddy/Caddyfile"])
    said = (r.stderr or r.stdout).strip().splitlines()
    return r.returncode == 0, said[-1] if said else ""


def reload_caddy() -> bool:
    r = run(compose() + ["exec", "-T", "caddy", "caddy", "reload", "--config", "/etc/caddy/Caddyfile", "--force"])
    if r.returncode != 0:
        r = run(compose() + ["restart", "caddy"])
    return r.returncode == 0


def served() -> list[dict]:
    """The sites Caddy has loaded: (host names, upstreams), from the adapted Caddyfile."""
    r = run(compose() + ["exec", "-T", "caddy", "caddy", "adapt", "--config", "/etc/caddy/Caddyfile"])
    if r.returncode != 0:
        return []
    try:
        cfg = json.loads(r.stdout)
    except ValueError:
        return []
    out: list[dict] = []

    def walk(routes, hosts):
        for rt in routes or []:
            h = list(hosts)
            for m in rt.get("match") or []:
                h = h + (m.get("host") or [])
            ups, paths = [], [p for m in rt.get("match") or [] for p in (m.get("path") or [])]
            for hd in rt.get("handle") or []:
                if hd.get("handler") == "reverse_proxy":
                    ups += [u.get("dial", "") for u in hd.get("upstreams") or []]
                if hd.get("handler") == "subroute":
                    walk(hd.get("routes"), h)
            if ups:
                out.append({"hosts": h, "paths": paths, "upstreams": ups})

    for srv in (cfg.get("apps", {}).get("http", {}).get("servers") or {}).values():
        walk(srv.get("routes"), [])
        listen = srv.get("listen") or []
        for item in out:
            item.setdefault("listen", listen)
    merged: dict[tuple, dict] = {}
    for item in out:
        merged[(tuple(item["hosts"]), tuple(item["paths"]), tuple(item["upstreams"]))] = item
    return list(merged.values())


def cert_info() -> dict:
    crt = HERE / "tls" / "web.crt"
    if not crt.is_file() or not shutil.which("openssl"):
        return {}
    r = subprocess.run(["openssl", "x509", "-in", str(crt), "-noout", "-enddate", "-issuer", "-ext", "subjectAltName"],
                       capture_output=True, text=True)
    info = {"names": re.findall(r"DNS:([^,\s]+)", r.stdout) + re.findall(r"IP Address:([^,\s]+)", r.stdout)}
    for line in r.stdout.splitlines():
        if line.startswith("notAfter="):
            info["not_after"] = line.split("=", 1)[1].strip()
        if line.startswith("issuer="):
            info["issuer"] = line.split("=", 1)[1].strip()
    return info


def write_state(entries: list[dict], ok: bool, message: str) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps({
        "at": dt.datetime.now(dt.timezone.utc).isoformat(), "ok": ok, "message": message, "entries": entries,
        "caddyfile": env("LABAPE_CADDYFILE") or "Caddyfile", "served": served(), "certificate": cert_info(),
        "reserved": sorted(reserved()),
    }, indent=2), encoding="utf-8")
    tmp.replace(STATE)


def current() -> list[dict]:
    out = []
    for f in sorted(SITES.glob("*.caddy")) if SITES.exists() else []:
        m = re.search(r"^(\S+) \{$", f.read_text(encoding="utf-8"), re.M)
        if m:
            out.append({"name": m.group(1)})
    return out


def apply(request: Path) -> int:
    try:
        entries = validate_all(json.loads(request.read_text(encoding="utf-8")).get("entries"))
    except (Refused, ValueError, OSError) as exc:
        print(f"webproxy: refused: {exc}", file=sys.stderr)
        return 2
    snapshot()
    write_set(entries)
    ok, why = validate_caddy()
    if ok:
        ok = cert_names()
        why = "" if ok else "the platform CA didn't sign the certificate with the new names"
    if ok:
        ok, why = validate_caddy()
    if not ok:
        restore()
        cert_names()
        write_state(current(), False, f"not applied, the previous sites are back: {why}")
        print(f"webproxy: not applied (the previous sites are back): {why}", file=sys.stderr)
        return 1
    if not reload_caddy():
        print("webproxy: Caddy didn't reload; see `docker compose logs caddy`", file=sys.stderr)
        return 1
    write_state(entries, True, f"{len(entries)} extra site(s) served")
    print(f"webproxy: {len(entries)} extra site(s) served")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "apply":
        return apply(Path(argv[2]))
    if len(argv) == 2 and argv[1] == "refresh":
        write_state(current(), True, "read")
        print("webproxy: state refreshed")
        return 0
    print("usage: proxy_sites.py apply REQUEST_JSON | refresh", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

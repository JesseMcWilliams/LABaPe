"""The stack's internal DNS (design §92, plan Planning_Internal-DNS.md): which names it answers, and the files that say so.

LABaPe computes the records from what it already knows (the stack's names, the Web proxy's sites, every environment
VM's address, manual records) and writes `hosts` and a `Corefile` into `update/dns/`. The CoreDNS service
(`labape-dns`, compose profile `dns`) reads them and reloads on change; the update agent only starts and stops it.
Anything else is forwarded to the upstream servers, or to the stack host's own resolvers when none are set.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import time
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import update, webproxy
from .config import get_settings
from .models import Environment, IpAllocation, Setting

KEY = "dns.config"
NAME_RE = webproxy.NAME_RE
MAX_MANUAL = 200
SOURCES = ("stack", "proxy", "environment", "manual")


class DnsError(ValueError):
    pass


def _ip(value: str, what: str) -> str:
    try:
        ip = ipaddress.ip_address(str(value).strip())
    except ValueError as exc:
        raise DnsError(f"{what}: {value!r} isn't an IP address") from exc
    if ip.version != 4 or ip.is_unspecified or ip.is_multicast:
        raise DnsError(f"{what}: {value!r} isn't a usable IPv4 address")
    return str(ip)


def config(db: Session) -> dict:
    row = db.get(Setting, KEY)
    c = dict(row.value or {}) if row else {}
    return {"enabled": bool(c.get("enabled", False)), "address": c.get("address", ""), "upstream": list(c.get("upstream", [])),
            "manual": list(c.get("manual", [])), "forward_ad": bool(c.get("forward_ad", True))}


def save(db: Session, c: dict) -> None:
    row = db.get(Setting, KEY)
    if row is None:
        db.add(Setting(key=KEY, value=c))
    else:
        row.value = c
    db.commit()


def check_settings(address: str, upstream: list[str]) -> tuple[str, list[str]]:
    """The stack's address (empty is allowed until it is enabled) and the upstream servers, validated."""
    addr = _ip(address, "the stack's address") if address.strip() else ""
    ups = [_ip(u, "upstream server") for u in upstream if str(u).strip()]
    if len(ups) > 4:
        raise DnsError("at most four upstream servers")
    return addr, ups


def check_manual(items: list[dict]) -> list[dict]:
    if len(items) > MAX_MANUAL:
        raise DnsError(f"at most {MAX_MANUAL} manual records")
    out, seen = [], set()
    for e in items:
        name = str(e.get("name", "")).strip().lower().rstrip(".")
        if not NAME_RE.match(name) or re.fullmatch(r"[0-9.]+", name):
            raise DnsError(f"{name!r} isn't a host name")
        if name in seen:
            raise DnsError(f"{name} is in the list twice")
        seen.add(name)
        out.append({"name": name, "address": _ip(e.get("address", ""), name), "note": str(e.get("note", ""))[:200]})
    return out


def domain() -> str:
    """The domain environment VMs are named under: that of the first of the stack's names that has one (the web name,
    Forgejo's, an alternative name), or `lab` when none does."""
    s = get_settings()
    names = [(urlsplit(s.public_url).hostname or "").lower(), s.forgejo_hostname.strip().lower()]
    names += [n.strip().lower() for n in s.alt_names.split(",") if n.strip()]
    for n in names:
        if "." in n and not re.fullmatch(r"[0-9.]+", n):
            return n.split(".", 1)[1]
    return "lab"


_scan_cache: tuple[float, list[dict], dict[int, dict[str, str]]] | None = None


def _scan(db: Session, fresh: bool = False) -> tuple[list[dict], dict[int, dict[str, str]]]:
    """(AD zones, VM addresses by environment id), read from each environment's inventory in the secret store, so
    kept for five minutes. The zones are the Active Directory domains of non-destroyed environments with a domain
    controller whose address is known: [{domain, servers, environment}]; two environments with the same domain
    name: the older one is used (a lab that reuses a name is still one zone). The addresses are every VM's
    `ansible_host`, which is where a DHCP VM's found address lands (a static one is also in `ip_allocations`)."""
    global _scan_cache
    if not fresh and _scan_cache and time.monotonic() - _scan_cache[0] < 300:
        return _scan_cache[1], _scan_cache[2]
    from .engine.vmaccess import _group, _hosts, _inventory
    from .remote import domain_names
    zones: dict[str, dict] = {}
    vms: dict[int, dict[str, str]] = {}
    for env in db.scalars(select(Environment).where(Environment.status != "destroyed").order_by(Environment.id)):
        try:
            inv = _inventory(db, env)
        except Exception:  # noqa: BLE001 — a store hiccup leaves this environment out until the next read
            continue
        hosts = _hosts(inv)
        found: dict[str, str] = {}
        for name, h in hosts.items():
            try:
                found[str(name)] = _ip(str((h or {}).get("ansible_host") or ""), str(name))
            except DnsError:
                pass                                   # a host name, or nothing found yet
        vms[env.id] = found
        try:
            domain = domain_names(db, env)[1].strip().lower().rstrip(".")
        except Exception:  # noqa: BLE001
            continue
        if not domain or not NAME_RE.match(domain) or domain in zones:
            continue
        alloc = {a.vm_name: a.address for a in db.scalars(select(IpAllocation).where(IpAllocation.environment_id == env.id))}
        servers = []
        for name in sorted(_group(inv, "domain_controller")):
            addr = str((hosts.get(name) or {}).get("ansible_host") or alloc.get(name) or "")
            try:
                servers.append(_ip(addr, name))
            except DnsError:
                pass
        if servers:
            zones[domain] = {"domain": domain, "servers": servers, "environment": env.name}
    out = list(zones.values())
    _scan_cache = (time.monotonic(), out, vms)
    return out, vms


def ad_zones(db: Session, fresh: bool = False) -> list[dict]:
    return _scan(db, fresh)[0]


def records(db: Session, fresh: bool = False) -> list[dict]:
    """Every name the resolver answers: {name, address, source, note}; a name appears once (the first source wins)."""
    c = config(db)
    stack = c["address"]
    out: dict[str, dict] = {}

    def add(name: str, address: str, source: str, note: str = "") -> None:
        if name and address and name not in out:
            out[name] = {"name": name, "address": address, "source": source, "note": note}

    for name in sorted(webproxy.reserved() - {"localhost"}):
        if not re.fullmatch(r"[0-9.]+", name):
            add(name, stack, "stack", "one of the stack's names")
    for e in webproxy.entries(db):
        add(e["name"], stack, "proxy", e.get("note", ""))
    dom = domain()
    envs = {e.id: e for e in db.scalars(select(Environment)).all()}
    for a in db.scalars(select(IpAllocation).order_by(IpAllocation.id)):
        env = envs.get(a.environment_id)
        if env is not None and env.status != "destroyed":
            add(f"{a.vm_name}.{env.name}.{dom}".lower(), a.address, "environment", f"VM {a.vm_name} of {env.name}")
    try:                                               # DHCP VMs: the address LABaPe found (the inventory's ansible_host)
        found = _scan(db, fresh)[1]
    except Exception:  # noqa: BLE001 — the secret store is down: the allocated names above still answer
        found = {}
    for env_id, vms in found.items():
        env = envs.get(env_id)
        for vm, addr in sorted(vms.items()):
            if env is not None:
                add(f"{vm}.{env.name}.{dom}".lower(), addr, "environment", f"VM {vm} of {env.name} (found address)")
    for m in c["manual"]:
        add(m["name"], m["address"], "manual", m.get("note", ""))
    return list(out.values())


def hosts_text(recs: list[dict]) -> str:
    lines = ["# Written by LABaPe (Admin -> DNS). Don't edit: the next change replaces it."]
    lines += [f"{r['address']} {r['name']}" for r in recs]
    return "\n".join(lines) + "\n"


def corefile_text(c: dict, zones: list[dict] | None = None) -> str:
    """The Corefile: a block per AD domain (the stack's own records first, then its domain controllers), then the rest."""
    upstream = " ".join(c["upstream"]) if c["upstream"] else "/etc/resolv.conf"
    out = ""
    for z in zones or []:
        out += (f"{z['domain']}:5353 {{\n    hosts /dns/hosts {{\n        fallthrough\n    }}\n"
                f"    forward . {' '.join(z['servers'])}\n    cache 30\n    errors\n}}\n")
    return out + (".:5353 {\n    hosts /dns/hosts {\n        fallthrough\n    }\n"
                  f"    forward . {upstream}\n    cache 30\n    reload\n    errors\n}}\n")


def folder():
    return update.folder() / "dns"


def _write(name: str, text: str) -> bool:
    p = folder() / name
    try:
        if p.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name("." + name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)
    return True


def sync(db: Session, fresh: bool = False) -> bool:
    """Write the hosts file and the Corefile when they changed; True if anything was written. Only when enabled."""
    c = config(db)
    if not c["enabled"] or not c["address"]:
        return False
    a = _write("hosts", hosts_text(records(db, fresh)))
    b = _write("Corefile", corefile_text(c, ad_zones(db, fresh) if c["forward_ad"] else []))
    return a or b


def probe(address: str, name: str, timeout: float = 3.0) -> dict:
    """Ask the resolver at `address` (UDP 53) for `name`'s A record: {ok, error}. ok means it answered with the
    same query id, no error code and at least one answer (a monitoring row, Planning_Internal-DNS D1b)."""
    import secrets
    import socket
    import struct
    qid = secrets.randbits(16)
    q = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0)
    for label in name.rstrip(".").split("."):
        q += bytes([len(label)]) + label.encode("idna")
    q += b"\x00" + struct.pack(">HH", 1, 1)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(q, (address, 53))
            data, _ = s.recvfrom(1500)
    except (OSError, UnicodeError) as exc:
        return {"ok": False, "error": str(exc)[:200] or "no answer"}
    if len(data) < 12:
        return {"ok": False, "error": "a short answer"}
    rid, flags, _, answers = struct.unpack(">HHHH", data[:8])
    if rid != qid:
        return {"ok": False, "error": "the answer is for another query"}
    if flags & 0xF or not answers:
        return {"ok": False, "error": f"{name} wasn't answered (code {flags & 0xF}, {answers} answers)"}
    return {"ok": True, "error": ""}


def health(db: Session) -> dict | None:
    """None when the resolver isn't set up; else {enabled, ok, error, address} from a query for one of its own names."""
    c = config(db)
    if not c["enabled"] or not c["address"]:
        return None
    recs = records(db)
    r = probe(c["address"], recs[0]["name"]) if recs else {"ok": True, "error": ""}
    return {"address": c["address"], **r}


def tick(db: Session) -> None:
    try:
        sync(db)
    except OSError:
        pass


def state() -> dict | None:
    """What the host last said about the service (update/dns.json, written by the agent)."""
    try:
        return json.loads((update.folder() / "dns.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def queue(op: str, actor: str, address: str = "") -> dict:
    if op not in ("enable", "disable"):
        raise DnsError(f"unknown operation {op!r}")
    if not update.agent_installed():
        raise DnsError("the update agent isn't installed on this host: run `docker compose --profile dns up -d labape-dns` in container/ after setting LABAPE_DNS_BIND in .env")
    if update.busy():
        raise DnsError("the update agent is busy with something else; try again when it has finished")
    extra = {"address": address} if op == "enable" else {}
    return update.write_request("dns", op, actor, **extra)

"""Environment definitions kept in Forgejo (design §90): one JSON file per environment in `labape/environments`.

LABaPe commits an environment's definition when it is created, changed as a draft, redeployed or destroyed, and
removes the file when the record is deleted (a commit, so the history stays). It is a record and a place to read
or diff definitions, never something the platform depends on: every call is best effort and a failure is only logged.
The API talks to Forgejo on the stack's own network with a repository-only token from the platform store
(`labape forgejo-secret`, name `api_token`, made by `ctl.sh envrepo`).
"""
from __future__ import annotations

import base64
import json
import logging

import httpx
from sqlalchemy.orm import Session

from . import forgejo
from .models import Environment

log = logging.getLogger(__name__)
API = "http://labape-forgejo:3000/api/v1"
ORG, REPO, BRANCH = "labape", "environments", "main"


def _path(env: Environment) -> str:
    return f"{env.name}/environment.json"


def document(env: Environment) -> str:
    """What is committed: the definition and where it runs; nothing secret (credentials never are in the spec)."""
    host = env.kvm_host.name if env.kvm_host is not None else None
    return json.dumps({"name": env.name, "kvm_host": host, "status": env.status, "created_by": env.created_by,
                       "expires_at": env.expires_at.isoformat() if env.expires_at else None, "spec": env.spec or {}},
                      indent=2, sort_keys=True) + "\n"


def _client(db: Session) -> httpx.Client | None:
    if not forgejo.hostname():
        return None
    token = forgejo.get(db, "api_token")
    if not token:
        return None
    return httpx.Client(base_url=API, headers={"Authorization": f"token {token}"}, timeout=8.0)


def _sha(c: httpx.Client, path: str) -> str | None:
    r = c.get(f"/repos/{ORG}/{REPO}/contents/{path}", params={"ref": BRANCH})
    return r.json().get("sha") if r.status_code == 200 else None


def record(db: Session, env: Environment, action: str, actor: str) -> bool:
    """Commit the environment's current definition ('created', 'drafted', 'deployed', 'destroyed'); False if not done."""
    try:
        c = _client(db)
        if c is None:
            return False
        with c:
            path = _path(env)
            body = {"content": base64.b64encode(document(env).encode()).decode(), "branch": BRANCH,
                    "message": f"{env.name}: {action} by {actor}"}
            sha = _sha(c, path)
            if sha:                                         # Forgejo: PUT changes a file (naming its sha), POST makes one
                body["sha"] = sha
            r = c.request("PUT" if sha else "POST", f"/repos/{ORG}/{REPO}/contents/{path}", json=body)
            return r.status_code in (200, 201)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("environment repository: %s not recorded for %s (%s)", action, env.name, exc.__class__.__name__)
        return False


def forget(db: Session, name: str, actor: str) -> bool:
    """The record was deleted: remove the file (the history keeps it)."""
    try:
        c = _client(db)
        if c is None:
            return False
        with c:
            path = f"{name}/environment.json"
            sha = _sha(c, path)
            if not sha:
                return False
            r = c.request("DELETE", f"/repos/{ORG}/{REPO}/contents/{path}",
                          json={"sha": sha, "branch": BRANCH, "message": f"{name}: deleted by {actor}"})
            return r.status_code == 200
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("environment repository: %s not removed (%s)", name, exc.__class__.__name__)
        return False


def source(db: Session, env: Environment) -> dict:
    """The Source section of an environment: where its definition lives and its latest commit, if any."""
    host = forgejo.hostname()
    if not host:
        return {"available": False, "reason": "Forgejo isn't part of this stack."}
    base = f"https://{host}/{ORG}/{REPO}"
    out = {"available": True, "repo_url": base, "file_url": f"{base}/src/branch/{BRANCH}/{_path(env)}",
           "history_url": f"{base}/commits/branch/{BRANCH}/{_path(env)}", "clone_https": f"{base}.git",
           "clone_ssh": f"ssh://git@{host}:{forgejo.get_settings_ssh_port()}/{ORG}/{REPO}.git", "recorded": False, "last": None}
    try:
        c = _client(db)
        if c is None:
            out["reason"] = "The environments repository isn't set up: Admin -> Forgejo -> Set up the environments repository."
            return out
        with c:
            r = c.get(f"/repos/{ORG}/{REPO}/commits", params={"path": _path(env), "limit": 1, "sha": BRANCH})
            if r.status_code == 200 and r.json():
                top = r.json()[0]
                out.update(recorded=True, last={"message": top["commit"]["message"].strip(),
                                                "when": top["commit"]["committer"]["date"], "sha": top["sha"][:10]})
            elif r.status_code not in (200, 404):
                out["reason"] = f"Forgejo answered HTTP {r.status_code}."
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        out["reason"] = f"Forgejo doesn't answer ({exc.__class__.__name__})."
    return out

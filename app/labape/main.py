"""The FastAPI application: API routers plus the built web UI (single-page app)."""
from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware

from .api import env_templates as env_templates_api
from .api import environments_vms
from .api import linked_library as linked_api
from .api import fixes as fixes_api
from .api import env_sharing
from .api import forgejo as forgejo_api
from .api import dns as dns_api
from .api import mailbox as mailbox_api
from .api import webproxy as webproxy_api
from .api import whatsnew as whatsnew_api
from .api import (admin, auth, ca, catalog, console, console_text, dashboard, certificates, env_hosts, help_docs, host_containers, host_disks, selftests as selftests_api, notifications as notifications_api, mcp as mcp_api, directory, env_secrets, environments, files, mail, package_updates, hosts, jobs, links,
                  maintenance, metrics, networks, quotas, remote, reports, secrets, settings, syslog, templates, tokens,
                  update, users)
from . import maintenance_mode
from .auth.oidc import is_own_origin
from .config import get_settings
from .db import session_factory
from .errors import on_http_error, on_validation_error
from .security import Principal, require_roles

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def create_app() -> FastAPI:
    s = get_settings()
    if not s.secret_key:
        raise RuntimeError("LABAPE_SECRET_KEY (or LABAPE_SECRET_KEY_FILE) must be set")
    public = urlsplit(s.public_url)
    origin = f"{public.scheme}://{public.netloc}"

    # The API description is for admins: served below behind the admin role, not publicly.
    app = FastAPI(title="LABaPe", docs_url=None, openapi_url=None, redoc_url=None)
    app.add_exception_handler(RequestValidationError, on_validation_error)
    app.add_exception_handler(HTTPException, on_http_error)

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        # SameSite=Lax already keeps the session cookie off cross-site
        # POSTs; this refuses any cross-origin write outright as well.
        # The loopback break-glass listener has its own origin, so it's allowed.
        if request.method not in SAFE_METHODS:
            req_origin = request.headers.get("origin")
            local = request.headers.get("x-labape-local") == "1"
            if req_origin and req_origin != origin and not is_own_origin(req_origin) and not local:
                return JSONResponse({"detail": "Cross-origin request refused"}, status_code=403)
            # Maintenance mode (design §23.3): no writes except the allowed few.
            if request.url.path.startswith("/api/") and not maintenance_mode.allowed(request.url.path):
                with session_factory()() as db:
                    state = maintenance_mode.get(db, cached=True)
                if state["active"]:
                    return JSONResponse({"detail": f"LABaPe is in maintenance: {state['reason']}. Changes are paused; "
                                                   "everything can still be viewed.", "maintenance": state},
                                        status_code=503)
        return await call_next(request)

    app.add_middleware(SessionMiddleware, secret_key=s.secret_key, session_cookie="labape_session",
                       max_age=s.session_hours * 3600, same_site="lax", https_only=public.scheme == "https")

    for r in (
        auth.router,
        hosts.router,
        networks.router,
        templates.router,
        environments.router,
        environments_vms.router,
        env_secrets.router,
        mail.router,
        notifications_api.router,
        package_updates.router,
        jobs.router,
        admin.router,
        reports.router,
        files.router,
        catalog.router,
        settings.router,
        directory.router,
        dashboard.router,
        settings.public_router,
        ca.router,
        maintenance.router,
        secrets.router,
        update.router,
        remote.router,
        console.router,
        console_text.router,
        certificates.router,
        env_hosts.router,
        host_disks.router,
        selftests_api.router,
        host_containers.router,
        mcp_api.router,
        syslog.router,
        links.router,
        tokens.router,
        metrics.router,
        quotas.router,
        help_docs.router,
        linked_api.router,
        env_templates_api.router,
        fixes_api.router,
        users.router,
        env_sharing.router,
        forgejo_api.router,
        webproxy_api.router,
        whatsnew_api.router,
        dns_api.router,
        mailbox_api.router,
    ):
        app.include_router(r)

    @app.get("/api/health")
    def health():
        with session_factory()() as db:
            return {"ok": True, "maintenance": maintenance_mode.get(db, cached=True)["active"]}

    @app.get("/api/openapi.json", include_in_schema=False)
    def openapi_json(_: Principal = Depends(require_roles("admin"))):
        return JSONResponse(app.openapi())

    @app.get("/api/docs", include_in_schema=False)
    def api_docs(_: Principal = Depends(require_roles("admin"))):
        return get_swagger_ui_html(openapi_url="/api/openapi.json", title="LABaPe API")

    web = s.web_dir
    index = web / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = (web / path).resolve()
        if path and candidate.is_file() and web.resolve() in candidate.parents:
            return FileResponse(candidate)
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse({"detail": "Web UI not built (LABAPE_WEB_DIR)"}, status_code=404)

    return app


def app_factory() -> FastAPI:  # uvicorn --factory entry point
    return create_app()


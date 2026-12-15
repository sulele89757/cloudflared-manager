from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from .audit import AuditLog
from .auth import (
    SessionManager,
    SetupTokenError,
    complete_setup,
    is_setup_complete,
    load_or_create_session_secret,
    verify_password,
)
from .cloudflare_api import CloudflareClient
from .config import Settings
from .config_editor import Route, parse_routes
from .docker_ctl import DockerController
from .operations import OperationService


COOKIE_NAME = "cloudflared_manager_session"
TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"


class SetupPayload(BaseModel):
    setup_token: str
    password: str
    password_confirm: str


class LoginPayload(BaseModel):
    password: str


class RoutePayload(BaseModel):
    hostname: str
    service: str
    old_hostname: str | None = None


def create_app(
    settings: Settings,
    cf: CloudflareClient | Any = None,
    docker: DockerController | Any = None,
) -> FastAPI:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    sessions = SessionManager(load_or_create_session_secret(settings.data_dir))
    cf = cf or CloudflareClient(settings.cf_zone_name, settings.cf_api_token)
    docker = docker or DockerController(
        settings.cloudflared_compose_file, settings.cloudflared_container
    )
    tunnel_target = f"{settings.tunnel_id}.cfargotunnel.com"
    audit = AuditLog(settings.data_dir / "audit.log")
    operations = OperationService(
        config_path=settings.cloudflared_config_file,
        cf=cf,
        docker=docker,
        journal_dir=settings.data_dir / "journal",
        tunnel_target=tunnel_target,
    )

    app = FastAPI(title="Cloudflared Manager", version="0.1.0")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    templates = Jinja2Templates(directory=TEMPLATES_DIR)

    def require_user(request: Request) -> str:
        username = sessions.verify(request.cookies.get(COOKIE_NAME, ""))
        if not username:
            raise HTTPException(status_code=401, detail="not authenticated")
        return username

    def set_session(response: JSONResponse) -> JSONResponse:
        response.set_cookie(
            COOKIE_NAME,
            sessions.issue("admin"),
            httponly=True,
            samesite="lax",
            path="/",
        )
        return response

    @app.get("/api/session")
    def session_state(request: Request) -> dict:
        return {
            "authenticated": bool(sessions.verify(request.cookies.get(COOKIE_NAME, ""))),
            "setup_complete": is_setup_complete(settings.data_dir),
        }

    @app.get("/")
    def index_page(request: Request):
        return templates.TemplateResponse(
            request, "index.html", {"tunnel_id": settings.tunnel_id}
        )

    @app.get("/setup")
    def setup_page(request: Request):
        return templates.TemplateResponse(request, "setup.html")

    @app.get("/login")
    def login_page(request: Request):
        return templates.TemplateResponse(request, "login.html")

    @app.post("/api/setup")
    def setup(payload: SetupPayload) -> JSONResponse:
        if is_setup_complete(settings.data_dir):
            raise HTTPException(status_code=409, detail="setup already complete")
        if payload.password != payload.password_confirm:
            raise HTTPException(status_code=400, detail="passwords do not match")
        try:
            complete_setup(
                settings.data_dir,
                payload.setup_token,
                settings.panel_setup_token,
                payload.password,
            )
        except SetupTokenError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        audit.append("setup", "admin password configured")
        return set_session(JSONResponse({"ok": True}))

    @app.post("/api/login")
    def login(payload: LoginPayload) -> JSONResponse:
        path = settings.data_dir / "admin.json"
        if not path.is_file():
            raise HTTPException(status_code=409, detail="setup not complete")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not verify_password(
            payload.password, str(data.get("password_hash", "")), str(data.get("salt", ""))
        ):
            raise HTTPException(status_code=401, detail="invalid password")
        return set_session(JSONResponse({"ok": True}))

    @app.post("/api/logout")
    def logout() -> JSONResponse:
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.get("/api/routes")
    def routes(_: str = Depends(require_user)) -> dict:
        items = []
        for route in parse_routes(settings.cloudflared_config_file.read_text(encoding="utf-8")):
            try:
                records = cf.get_records(route.hostname)
                dns_status = (
                    "ok"
                    if any(
                        record.type == "CNAME"
                        and record.content == tunnel_target
                        and record.proxied
                        for record in records
                    )
                    else "needs_fix"
                )
            except Exception:
                dns_status = "unknown"
            items.append(
                {
                    "hostname": route.hostname,
                    "service": route.service,
                    "dns_status": dns_status,
                }
            )
        return {
            "routes": items,
            "container_running": docker.is_running(),
            "tunnel": settings.tunnel_id,
        }

    @app.post("/api/routes/check")
    def check_route(payload: RoutePayload, _: str = Depends(require_user)) -> dict:
        route = Route(payload.hostname, payload.service, {})
        plan = (
            operations.plan_update(payload.old_hostname, route)
            if payload.old_hostname
            else operations.plan_add(route)
        )
        return {"actions": [asdict(action) for action in plan.actions]}

    @app.post("/api/routes")
    def add_route(payload: RoutePayload, _: str = Depends(require_user)) -> dict:
        route = Route(payload.hostname, payload.service, {})
        result = operations.execute(operations.plan_add(route))
        if not result.ok:
            raise HTTPException(status_code=409, detail=asdict(result))
        return asdict(result)

    @app.put("/api/routes/{hostname}")
    def update_route(
        hostname: str, payload: RoutePayload, _: str = Depends(require_user)
    ) -> dict:
        route = Route(payload.hostname, payload.service, {})
        result = operations.execute(operations.plan_update(hostname, route))
        if not result.ok:
            raise HTTPException(status_code=409, detail=asdict(result))
        return asdict(result)

    @app.delete("/api/routes/{hostname}")
    def delete_route(hostname: str, _: str = Depends(require_user)) -> dict:
        result = operations.execute(operations.plan_delete(hostname))
        if not result.ok:
            raise HTTPException(status_code=409, detail=asdict(result))
        return asdict(result)

    @app.post("/api/dns/fix/{hostname}")
    def fix_dns(hostname: str, _: str = Depends(require_user)) -> dict:
        cf.ensure_cname(hostname, tunnel_target)
        audit.append("dns_fix", hostname)
        return {"ok": True}

    @app.post("/api/service/restart")
    def restart(_: str = Depends(require_user)) -> dict:
        result = docker.recreate()
        if not result.ok:
            raise HTTPException(status_code=409, detail=result.stderr)
        audit.append("restart", "cloudflared recreated")
        return {"ok": True}

    @app.post("/api/rollback/last")
    def rollback(_: str = Depends(require_user)) -> dict:
        result = operations.rollback_last()
        if not result.ok:
            raise HTTPException(status_code=409, detail=asdict(result))
        return asdict(result)

    @app.get("/api/audit")
    def audit_log(_: str = Depends(require_user)) -> dict:
        return {"items": audit.recent()}

    return app

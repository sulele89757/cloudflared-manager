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
from .config import Settings, load_settings
from .config_editor import Route, parse_routes
from .docker_ctl import DockerController
from .operations import OperationService
from .tunnel_state import ensure_config, load_tunnel_status
from .validation import HostnameValidationError, validate_managed_hostname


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
    settings: Settings | None = None,
    cf: CloudflareClient | Any = None,
    docker: DockerController | Any = None,
) -> FastAPI:
    if settings is None:
        settings = load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    sessions = SessionManager(load_or_create_session_secret(settings.data_dir))
    cf = cf or CloudflareClient(settings.cf_zone_name, settings.cf_api_token)
    docker = docker or DockerController(
        settings.cloudflared_compose_file, settings.cloudflared_container
    )
    tunnel_target = f"{settings.tunnel_id}.cfargotunnel.com"
    audit = AuditLog(settings.data_dir / "audit.log")
    credentials_path = settings.cloudflared_config_file.parent / (
        f"{settings.tunnel_id}.json"
    )
    tunnel_status = {"current": ensure_config(
        settings.cloudflared_config_file, credentials_path, settings.tunnel_id
    )}
    operations = OperationService(
        config_path=settings.cloudflared_config_file,
        cf=cf,
        docker=docker,
        journal_dir=settings.data_dir / "journal",
        tunnel_target=tunnel_target,
        audit=audit,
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

    def managed_hostname(hostname: str) -> str:
        try:
            return validate_managed_hostname(hostname, settings.cf_zone_name)
        except HostnameValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def result_detail(result: Any) -> str:
        labels = {
            "CONFIG_APPLIED_RECREATE_FAILED": "配置已写入，重建失败",
            "DNS_FAILED": "DNS 操作失败",
            "CONFIG_FAILED": "配置写入失败",
            "DOCKER_FAILED": "容器操作失败",
        }
        return f"{labels.get(result.state, result.state)}：{result.message}"

    def refresh_tunnel_status():
        tunnel_status["current"] = load_tunnel_status(
            settings.cloudflared_config_file, credentials_path, settings.tunnel_id
        )
        return tunnel_status["current"]

    def require_ready() -> None:
        status = refresh_tunnel_status()
        if not status.ready:
            raise HTTPException(
                status_code=409, detail=status.reason or "tunnel is not ready"
            )

    @app.get("/api/session")
    def session_state(request: Request) -> dict:
        return {
            "authenticated": bool(sessions.verify(request.cookies.get(COOKIE_NAME, ""))),
            "setup_complete": is_setup_complete(settings.data_dir),
        }

    @app.get("/api/tunnel/status")
    def tunnel_status_endpoint() -> dict:
        return asdict(refresh_tunnel_status())

    @app.post("/api/status/recheck")
    def recheck_status() -> dict:
        tunnel_status["current"] = ensure_config(
            settings.cloudflared_config_file, credentials_path, settings.tunnel_id
        )
        return asdict(tunnel_status["current"])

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
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="admin config is corrupted") from exc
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
        config_text = (
            settings.cloudflared_config_file.read_text(encoding="utf-8")
            if settings.cloudflared_config_file.is_file()
            else ""
        )
        for route in parse_routes(config_text):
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
        hostname = managed_hostname(payload.hostname)
        route = Route(hostname, payload.service, {})
        plan = (
            operations.plan_update(managed_hostname(payload.old_hostname), route)
            if payload.old_hostname
            else operations.plan_add(route)
        )
        return {"actions": [asdict(action) for action in plan.actions]}

    @app.post("/api/routes")
    def add_route(
        payload: RoutePayload,
        _: str = Depends(require_user),
        __: None = Depends(require_ready),
    ) -> dict:
        route = Route(managed_hostname(payload.hostname), payload.service, {})
        result = operations.execute(operations.plan_add(route))
        if not result.ok:
            raise HTTPException(status_code=409, detail=result_detail(result))
        return asdict(result)

    @app.put("/api/routes/{hostname}")
    def update_route(
        hostname: str,
        payload: RoutePayload,
        _: str = Depends(require_user),
        __: None = Depends(require_ready),
    ) -> dict:
        route = Route(managed_hostname(payload.hostname), payload.service, {})
        result = operations.execute(
            operations.plan_update(managed_hostname(hostname), route)
        )
        if not result.ok:
            raise HTTPException(status_code=409, detail=result_detail(result))
        return asdict(result)

    @app.delete("/api/routes/{hostname}")
    def delete_route(
        hostname: str,
        _: str = Depends(require_user),
        __: None = Depends(require_ready),
    ) -> dict:
        result = operations.execute(
            operations.plan_delete(managed_hostname(hostname))
        )
        if not result.ok:
            raise HTTPException(status_code=409, detail=result_detail(result))
        return asdict(result)

    @app.post("/api/dns/fix/{hostname}")
    def fix_dns(
        hostname: str,
        _: str = Depends(require_user),
        __: None = Depends(require_ready),
    ) -> dict:
        name = managed_hostname(hostname)
        managed = {route.hostname for route in parse_routes(
            settings.cloudflared_config_file.read_text(encoding="utf-8")
        )}
        if name not in managed:
            raise HTTPException(status_code=400, detail="hostname is not a managed route")
        cf.ensure_cname(name, tunnel_target)
        audit.append("dns_fix", name)
        return {"ok": True}

    @app.post("/api/service/restart")
    def restart(
        _: str = Depends(require_user), __: None = Depends(require_ready)
    ) -> dict:
        result = docker.recreate()
        if not result.ok:
            raise HTTPException(status_code=409, detail=result.stderr)
        audit.append("restart", "cloudflared recreated")
        return {"ok": True}

    @app.post("/api/rollback/last")
    def rollback(
        _: str = Depends(require_user), __: None = Depends(require_ready)
    ) -> dict:
        result = operations.rollback_last()
        if not result.ok:
            raise HTTPException(status_code=409, detail=result_detail(result))
        return asdict(result)

    @app.get("/api/audit")
    def audit_log(_: str = Depends(require_user)) -> dict:
        return {"items": audit.recent()}

    return app

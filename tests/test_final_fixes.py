import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.cloudflare_api import DnsSnapshot
from app.config import Settings
from app.config_editor import parse_routes, rename_route
from app.docker_ctl import CommandResult
from app.main import create_app
from app.validation import HostnameValidationError, validate_managed_hostname


TUNNEL_ID = "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7"
CREDENTIALS_FILE = f"/etc/cloudflared/{TUNNEL_ID}.json"
CONFIG = f"""tunnel: {TUNNEL_ID}
credentials-file: {CREDENTIALS_FILE}
ingress:
  - hostname: old.685881.xyz
    service: http://host.docker.internal:1
    path: ^/api
  - service: http_status:404
"""


class FakeCF:
    def __init__(self):
        self.calls = []

    def get_records(self, hostname):
        return []

    def ensure_cname(self, hostname, target):
        self.calls.append(("ensure", hostname, target))
        return DnsSnapshot([])

    def delete_managed_cname(self, hostname, target):
        self.calls.append(("delete", hostname, target))
        return DnsSnapshot([])

    def restore(self, hostname, snapshot):
        pass


class FailingDocker:
    def is_running(self):
        return True

    def recreate(self):
        return CommandResult(False, "", "docker failed", 1)


class OKDocker:
    def is_running(self):
        return True

    def recreate(self):
        return CommandResult(True, "", "", 0)


def make_settings(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    config_path = tmp_path / "config.yml"
    config_path.write_text(CONFIG, encoding="utf-8")
    (tmp_path / f"{TUNNEL_ID}.json").write_text(
        json.dumps({"TunnelID": TUNNEL_ID, "AccountTag": "acct"}), encoding="utf-8"
    )
    return Settings(
        cf_api_token="token",
        cf_zone_name="685881.xyz",
        panel_setup_token="setup-token",
        cloudflared_project_dir=tmp_path,
        cloudflared_compose_file=tmp_path / "docker-compose.yml",
        cloudflared_config_file=config_path,
        cloudflared_container="other-tunnel",
        tunnel_id="1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7",
        port=8066,
        data_dir=data_dir,
    )


def authed_client(app):
    client = TestClient(app)
    client.post(
        "/api/setup",
        json={
            "setup_token": "setup-token",
            "password": "long-password",
            "password_confirm": "long-password",
        },
    )
    return client


def test_rename_route_removes_old_and_preserves_unknown_fields():
    result = rename_route(
        CONFIG,
        "old.685881.xyz",
        "new.685881.xyz",
        "http://host.docker.internal:2",
    )
    assert "old.685881.xyz" not in result
    assert "new.685881.xyz" in result
    assert "path: ^/api" in result


def test_hostname_validation_rejects_wildcard_and_root():
    for hostname in ["*.685881.xyz", "685881.xyz", "a.other.example"]:
        try:
            validate_managed_hostname(hostname, "685881.xyz")
        except HostnameValidationError:
            pass
        else:
            raise AssertionError(f"should reject {hostname}")


def test_parse_routes_ignores_non_string_hostname():
    text = """ingress:
  - hostname:
      - a.685881.xyz
      - b.685881.xyz
    service: http://host.docker.internal:1
  - service: http_status:404
"""
    assert parse_routes(text) == []


def test_api_audit_contains_operation_events(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings, cf=FakeCF(), docker=OKDocker())
    with authed_client(app) as client:
        response = client.post(
            "/api/routes",
            json={"hostname": "add.685881.xyz", "service": "http://host.docker.internal:3"},
        )
        assert response.status_code == 200
        audit = client.get("/api/audit").json()
    assert any(item["action"] == "execute_ok" for item in audit["items"])


def test_recreate_failure_detail_is_human_readable(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings, cf=FakeCF(), docker=FailingDocker())
    with authed_client(app) as client:
        response = client.post(
            "/api/routes",
            json={"hostname": "add.685881.xyz", "service": "http://host.docker.internal:3"},
        )
    assert response.status_code == 409
    assert "配置已写入" in response.json()["detail"]


def test_dns_fix_rejects_unmanaged_hostname(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings, cf=FakeCF(), docker=OKDocker())
    with authed_client(app) as client:
        response = client.post("/api/dns/fix/unmanaged.685881.xyz")
    assert response.status_code == 400


def test_config_backup_file_created(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings, cf=FakeCF(), docker=OKDocker())
    with authed_client(app) as client:
        response = client.post(
            "/api/routes",
            json={"hostname": "add.685881.xyz", "service": "http://host.docker.internal:3"},
        )
    assert response.status_code == 200
    backups = list((settings.data_dir / "backups").glob("config.yml.bak-*"))
    assert backups

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.cloudflare_api import DnsSnapshot
from app.config import Settings
from app.docker_ctl import CommandResult
from app.main import create_app


TUNNEL_ID = "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7"
CREDENTIALS_FILE = f"/etc/cloudflared/{TUNNEL_ID}.json"
CONFIG = f"""tunnel: {TUNNEL_ID}
credentials-file: {CREDENTIALS_FILE}
ingress:
  - hostname: ban.685881.xyz
    service: http://host.docker.internal:9898
  - service: http_status:404
"""


class FakeCF:
    def __init__(self):
        self.ensured = []

    def get_records(self, hostname):
        return []

    def ensure_cname(self, hostname, target):
        self.ensured.append((hostname, target))
        return DnsSnapshot([])

    def delete_managed_cname(self, hostname, target):
        return DnsSnapshot([])

    def restore(self, hostname, snapshot):
        pass


class FakeDocker:
    def is_running(self):
        return True

    def recreate(self):
        return CommandResult(True, "ok", "", 0)


def make_app(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    config_path = tmp_path / "config.yml"
    config_path.write_text(CONFIG, encoding="utf-8")
    (tmp_path / f"{TUNNEL_ID}.json").write_text(
        json.dumps({"TunnelID": TUNNEL_ID, "AccountTag": "acct"}), encoding="utf-8"
    )
    settings = Settings(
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
    cf = FakeCF()
    return create_app(settings, cf=cf, docker=FakeDocker()), cf


def test_create_app_can_be_used_as_factory(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("CF_API_TOKEN", "token")
    monkeypatch.setenv("PANEL_SETUP_TOKEN", "setup-token")
    monkeypatch.setenv("CF_ZONE_NAME", "685881.xyz")
    monkeypatch.setenv("TUNNEL_ID", "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))

    app = create_app()

    assert any(route.path == "/api/session" for route in app.routes)


def test_routes_requires_auth(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/routes").status_code == 401


def test_setup_requires_setup_token(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/api/setup",
            json={
                "setup_token": "wrong",
                "password": "long-password",
                "password_confirm": "long-password",
            },
        )
    assert response.status_code == 403


def test_routes_returns_status_after_setup(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        setup = client.post(
            "/api/setup",
            json={
                "setup_token": "setup-token",
                "password": "long-password",
                "password_confirm": "long-password",
            },
        )
        assert setup.status_code == 200
        response = client.get("/api/routes")
        assert response.status_code == 200
        data = response.json()
        assert data["container_running"] is True
        assert any(r["hostname"] == "ban.685881.xyz" for r in data["routes"])
        assert "dns_status" in data["routes"][0]


def test_routes_check_returns_plan_actions(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        client.post(
            "/api/setup",
            json={
                "setup_token": "setup-token",
                "password": "long-password",
                "password_confirm": "long-password",
            },
        )
        response = client.post(
            "/api/routes/check",
            json={"hostname": "etf.685881.xyz", "service": "http://host.docker.internal:18880"},
        )
    assert response.status_code == 200
    assert [a["kind"] for a in response.json()["actions"]] == ["dns", "config", "docker"]


def test_dns_fix_endpoint(tmp_path):
    app, cf = make_app(tmp_path)
    with TestClient(app) as client:
        client.post(
            "/api/setup",
            json={
                "setup_token": "setup-token",
                "password": "long-password",
                "password_confirm": "long-password",
            },
        )
        response = client.post("/api/dns/fix/ban.685881.xyz")
    assert response.status_code == 200
    assert cf.ensured

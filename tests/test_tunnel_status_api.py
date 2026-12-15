import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


TUNNEL_ID = "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7"


class FakeCF:
    def get_records(self, hostname):
        return []

    def ensure_cname(self, hostname, target):
        raise AssertionError("must not be called while tunnel is not ready")

    def delete_managed_cname(self, hostname, target):
        raise AssertionError("must not be called while tunnel is not ready")

    def restore(self, hostname, snapshot):
        raise AssertionError("must not be called while tunnel is not ready")


class FakeDocker:
    def is_running(self):
        return False

    def recreate(self):
        raise AssertionError("must not be called while tunnel is not ready")


def make_bad_app(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        "tunnel: wrong-tunnel\ncredentials-file: /etc/cloudflared/wrong.json\n"
        "ingress:\n  - service: http_status:404\n",
        encoding="utf-8",
    )
    credentials_path = tmp_path / f"{TUNNEL_ID}.json"
    credentials_path.write_text(
        json.dumps({"TunnelID": TUNNEL_ID, "AccountTag": "acct"}), encoding="utf-8"
    )
    settings = Settings(
        cf_api_token="token",
        cf_zone_name="685881.xyz",
        panel_setup_token="setup-token",
        cloudflared_project_dir=tmp_path,
        cloudflared_compose_file=tmp_path / "docker-compose.yml",
        cloudflared_config_file=config_path,
        cloudflared_container="cloudflared",
        tunnel_id=TUNNEL_ID,
        port=8066,
        data_dir=data_dir,
    )
    return create_app(settings, cf=FakeCF(), docker=FakeDocker())


def setup(client: TestClient) -> None:
    response = client.post(
        "/api/setup",
        json={
            "setup_token": "setup-token",
            "password": "long-password",
            "password_confirm": "long-password",
        },
    )
    assert response.status_code == 200


def test_recheck_allowed_when_tunnel_not_ready(tmp_path):
    with TestClient(make_bad_app(tmp_path)) as client:
        setup(client)
        response = client.post("/api/status/recheck")
    assert response.status_code == 200
    assert response.json()["ready"] is False


def test_add_route_blocked_when_tunnel_not_ready(tmp_path):
    with TestClient(make_bad_app(tmp_path)) as client:
        setup(client)
        response = client.post(
            "/api/routes",
            json={
                "hostname": "add.685881.xyz",
                "service": "http://host.docker.internal:1",
            },
        )
    assert response.status_code == 409
    assert "tunnel" in response.json()["detail"].lower()


def test_auth_endpoints_allowed_when_tunnel_not_ready(tmp_path):
    with TestClient(make_bad_app(tmp_path)) as client:
        assert client.get("/api/session").status_code == 200
        assert client.post(
            "/api/setup",
            json={
                "setup_token": "setup-token",
                "password": "long-password",
                "password_confirm": "long-password",
            },
        ).status_code == 200
        assert client.post(
            "/api/login", json={"password": "long-password"}
        ).status_code == 200

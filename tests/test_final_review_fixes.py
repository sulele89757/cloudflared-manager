import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings, load_settings
from app.main import create_app
from app.tunnel_state import load_tunnel_status


TUNNEL_ID = "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7"


class FakeCF:
    def get_records(self, hostname):
        return []

    def ensure_cname(self, hostname, target):
        return type("Snapshot", (), {"records": []})()

    def delete_managed_cname(self, hostname, target):
        return type("Snapshot", (), {"records": []})()

    def restore(self, hostname, snapshot):
        pass


class FakeDocker:
    def is_running(self):
        return True

    def recreate(self):
        return type("Result", (), {"ok": True, "stderr": ""})()


def make_ready_app(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        f"tunnel: {TUNNEL_ID}\n"
        f"credentials-file: /etc/cloudflared/{TUNNEL_ID}.json\n"
        "ingress:\n  - service: http_status:404\n",
        encoding="utf-8",
    )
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
        cloudflared_container="cloudflared",
        tunnel_id=TUNNEL_ID,
        port=8066,
        data_dir=data_dir,
    )
    return create_app(settings, cf=FakeCF(), docker=FakeDocker()), config_path


def setup(client):
    response = client.post(
        "/api/setup",
        json={
            "setup_token": "setup-token",
            "password": "long-password",
            "password_confirm": "long-password",
        },
    )
    assert response.status_code == 200


def test_stale_state_blocks_write_after_ready(tmp_path):
    app, config_path = make_ready_app(tmp_path)
    with TestClient(app) as client:
        setup(client)
        config_path.write_text("tunnel: wrong\ncredentials-file: wrong\n", encoding="utf-8")
        response = client.post(
            "/api/routes",
            json={"hostname": "add.685881.xyz", "service": "http://host.docker.internal:1"},
        )
    assert response.status_code == 409


def test_malformed_credentials_json_returns_blocked(tmp_path):
    credentials = tmp_path / f"{TUNNEL_ID}.json"
    credentials.write_text("not json", encoding="utf-8")
    status = load_tunnel_status(tmp_path / "config.yml", credentials, TUNNEL_ID)
    assert status.ready is False
    assert "凭据" in status.reason


def test_wrong_shaped_credentials_returns_blocked(tmp_path):
    credentials = tmp_path / f"{TUNNEL_ID}.json"
    credentials.write_text("[]", encoding="utf-8")
    status = load_tunnel_status(tmp_path / "config.yml", credentials, TUNNEL_ID)
    assert status.ready is False
    assert "凭据" in status.reason


def test_credentials_file_mismatch_blocks(tmp_path):
    credentials = tmp_path / f"{TUNNEL_ID}.json"
    credentials.write_text(json.dumps({"TunnelID": TUNNEL_ID}), encoding="utf-8")
    config = tmp_path / "config.yml"
    config.write_text(
        f"tunnel: {TUNNEL_ID}\ncredentials-file: /etc/cloudflared/other.json\n",
        encoding="utf-8",
    )
    status = load_tunnel_status(config, credentials, TUNNEL_ID)
    assert status.ready is False
    assert "credentials-file" in status.reason


def test_settings_defaults_use_integrated_paths(monkeypatch, tmp_path):
    for name in [
        "CLOUDFLARED_PROJECT_DIR",
        "CLOUDFLARED_COMPOSE_FILE",
        "CLOUDFLARED_CONFIG_FILE",
        "CLOUDFLARED_CONTAINER",
    ]:
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text(
        "CF_API_TOKEN=token\nPANEL_SETUP_TOKEN=setup\n", encoding="utf-8"
    )
    settings = load_settings(tmp_path / ".env")
    assert settings.cloudflared_project_dir == Path("/app/cloudflared")
    assert settings.cloudflared_config_file == Path("/app/cloudflared/config.yml")
    assert settings.cloudflared_container == "cloudflared"


def test_all_write_endpoints_blocked_when_not_ready(tmp_path):
    from tests.test_tunnel_status_api import make_bad_app, setup as setup_bad

    with TestClient(make_bad_app(tmp_path)) as client:
        setup_bad(client)
        cases = [
            ("post", "/api/routes", {"hostname": "a.685881.xyz", "service": "http://h:1"}),
            ("put", "/api/routes/ban.685881.xyz", {"hostname": "a.685881.xyz", "service": "http://h:1"}),
            ("delete", "/api/routes/ban.685881.xyz", None),
            ("post", "/api/dns/fix/ban.685881.xyz", None),
            ("post", "/api/service/restart", None),
            ("post", "/api/rollback/last", None),
        ]
        for method, path, payload in cases:
            response = client.request(method, path, json=payload) if payload else client.request(method, path)
            assert response.status_code == 409, path


def test_migration_doc_stop_before_start_order():
    text = Path("docs/DEPLOY.md").read_text(encoding="utf-8")
    migration = text.split("## 3.1 从旧 cloudflared 项目迁移", 1)[1]
    stop = migration.index("docker compose -f /vol1/1000/docker/other-services/docker-compose.yml down")
    start = migration.index("docker compose -f docker-compose.ghcr.yml up -d")
    assert stop < start


def test_malformed_yaml_returns_blocked(tmp_path):
    credentials = tmp_path / f"{TUNNEL_ID}.json"
    credentials.write_text(json.dumps({"TunnelID": TUNNEL_ID}), encoding="utf-8")
    config = tmp_path / "config.yml"
    config.write_text("tunnel: [\n", encoding="utf-8")
    status = load_tunnel_status(config, credentials, TUNNEL_ID)
    assert status.ready is False
    assert "config" in status.reason.lower()


def test_config_write_oserror_returns_blocked(tmp_path, monkeypatch):
    from app import tunnel_state

    credentials = tmp_path / f"{TUNNEL_ID}.json"
    credentials.write_text(json.dumps({"TunnelID": TUNNEL_ID}), encoding="utf-8")
    config = tmp_path / "config.yml"

    def fail_write(*args, **kwargs):
        raise OSError("read-only")

    monkeypatch.setattr(tunnel_state.Path, "write_text", fail_write)
    status = tunnel_state.ensure_config(config, credentials, TUNNEL_ID)
    assert status.ready is False
    assert "写入" in status.reason


def test_status_endpoints_available_while_blocked(tmp_path):
    from tests.test_tunnel_status_api import make_bad_app, setup as setup_bad

    with TestClient(make_bad_app(tmp_path)) as client:
        setup_bad(client)
        assert client.get("/api/tunnel/status").status_code == 200
        assert client.post("/api/status/recheck").status_code == 200
        assert client.post("/api/logout").status_code == 200


def test_recheck_button_is_in_topbar(tmp_path):
    from tests.test_ui import make_app

    with TestClient(make_app(tmp_path)) as client:
        response = client.get("/")
    topbar = response.text.split('<div class="topbar-actions">', 1)[1].split("</div>", 1)[0]
    assert "recheck-tunnel" in topbar

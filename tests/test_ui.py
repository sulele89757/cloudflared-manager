from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_app(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        "tunnel: test\ningress:\n  - service: http_status:404\n", encoding="utf-8"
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
    return create_app(settings)


def test_index_returns_html(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "Cloudflared Manager" in response.text
    assert '<table' in response.text


def test_setup_page_returns_html(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        response = client.get("/setup")
    assert response.status_code == 200
    assert "Setup Token" in response.text


def test_index_has_tunnel_status_banner(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        response = client.get("/")
    assert 'id="tunnel-status-banner"' in response.text
    assert 'id="recheck-tunnel"' in response.text


def test_login_page_returns_html(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        response = client.get("/login")
    assert response.status_code == 200
    assert "登录" in response.text

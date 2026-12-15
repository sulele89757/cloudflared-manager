import re
from collections import Counter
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


REQUIRED_INDEX_IDS = {
    "add-route",
    "recheck-tunnel",
    "restart-service",
    "rollback-last",
    "tunnel-status-banner",
    "tunnel-status-reason",
    "container-status",
    "main-content",
    "routes-heading",
    "routes-caption",
    "route-body",
    "audit-list",
    "editor-dialog",
    "editor-title",
    "editor-form",
    "old-hostname",
    "hostname",
    "service",
    "plan-preview",
    "editor-error",
    "editor-cancel",
    "editor-submit",
    "confirm-dialog",
    "confirm-title",
    "confirm-detail",
    "confirm-delete",
    "toast",
}


def test_index_preserves_all_dom_ids(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        html = client.get("/").text

    for element_id in REQUIRED_INDEX_IDS:
        assert f'id="{element_id}"' in html, f"missing DOM id: {element_id}"


def test_index_has_link_status_band(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        html = client.get("/").text

    assert 'class="link-band"' in html
    assert 'role="img" aria-label="链路结构：Cloudflare Edge → Tunnel → Local Port"' in html
    assert "Cloudflare Edge" in html
    assert "Local Port" in html


def test_index_uses_ledger_and_change_order_vocabulary(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        html = client.get("/").text

    assert "路由账本" in html
    assert "执行日志" in html
    assert "变更单" in html
    assert "确认单" in html


def test_base_layout_keeps_local_stylesheet_and_adds_skip_link(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        html = client.get("/").text

    assert 'href="/static/style.css"' in html
    assert 'href="#main-content"' in html
    assert 'id="main-content"' in html


def test_login_and_setup_are_access_panels(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        for path in ("/login", "/setup"):
            html = client.get(path).text
            assert "access-panel" in html, f"{path} must use the access panel"
            assert 'id="main-content"' in html


def test_app_js_renders_status_dots_instead_of_glyphs():
    source = (Path(__file__).resolve().parents[1] / "app/static/app.js").read_text(
        encoding="utf-8"
    )
    assert "status-dot" in source
    assert "✓ Tunnel" not in source
    assert "✗ 需修复" not in source


def test_all_pages_return_html_with_local_stylesheet(tmp_path):
    pages = (
        ("/", "Cloudflared Manager"),
        ("/login", "登录"),
        ("/setup", "Setup Token"),
    )
    with TestClient(make_app(tmp_path)) as client:
        for path, marker in pages:
            response = client.get(path)
            assert response.status_code == 200, path
            assert not response.history, f"{path} must not redirect"
            assert response.headers["content-type"].startswith("text/html")
            assert marker in response.text
            assert 'href="/static/style.css"' in response.text


def test_all_pages_have_unique_dom_ids(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        for path in ("/", "/login", "/setup"):
            ids = re.findall(r'\bid="([^"]+)"', client.get(path).text)
            duplicates = [value for value, count in Counter(ids).items() if count > 1]
            assert not duplicates, f"{path} has duplicate DOM ids: {duplicates}"


def test_login_and_setup_keep_required_form_ids(tmp_path):
    required = {
        "/login": {"main-content", "login-title", "login-form", "password", "form-error"},
        "/setup": {
            "main-content",
            "setup-title",
            "setup-form",
            "setup-token",
            "password",
            "password-confirm",
            "form-error",
        },
    }
    with TestClient(make_app(tmp_path)) as client:
        for path, expected in required.items():
            html = client.get(path).text
            for element_id in expected:
                assert f'id="{element_id}"' in html, f"{path} missing DOM id: {element_id}"


def test_main_landmark_is_unique_and_skip_target_exists(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        for path in ("/", "/login", "/setup"):
            html = client.get(path).text
            assert html.count("<main") == 1, f"{path} must have exactly one main landmark"
            assert 'href="#main-content"' in html
            assert 'id="main-content"' in html

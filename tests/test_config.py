from pathlib import Path

from app.config import load_settings


def test_load_settings_maps_env(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("CF_API_TOKEN", "token")
    monkeypatch.setenv("CF_ZONE_NAME", "685881.xyz")
    monkeypatch.setenv("PANEL_SETUP_TOKEN", "setup")
    monkeypatch.setenv("TUNNEL_ID", "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7")

    settings = load_settings(tmp_path / ".env")

    assert settings.cf_api_token == "token"
    assert settings.cf_zone_name == "685881.xyz"
    assert settings.panel_setup_token == "setup"
    assert settings.tunnel_id == "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7"


def test_load_settings_ignores_cloudflared_path_env(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("CF_API_TOKEN", "token")
    monkeypatch.setenv("PANEL_SETUP_TOKEN", "setup")
    monkeypatch.setenv("CLOUDFLARED_PROJECT_DIR", "/tmp/custom")
    monkeypatch.setenv("CLOUDFLARED_COMPOSE_FILE", "/tmp/custom/compose.yml")
    monkeypatch.setenv("CLOUDFLARED_CONFIG_FILE", "/tmp/custom/config.yml")
    monkeypatch.setenv("CLOUDFLARED_CONTAINER", "custom-tunnel")

    settings = load_settings(tmp_path / ".env")

    assert settings.cloudflared_project_dir == Path("/app/cloudflared")
    assert settings.cloudflared_compose_file == Path("/app/docker-compose.yml")
    assert settings.cloudflared_config_file == Path("/app/cloudflared/config.yml")
    assert settings.cloudflared_container == "cloudflared"

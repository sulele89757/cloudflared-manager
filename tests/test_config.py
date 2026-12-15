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

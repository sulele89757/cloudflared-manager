from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    cf_api_token: str
    cf_zone_name: str
    panel_setup_token: str
    cloudflared_project_dir: Path
    cloudflared_compose_file: Path
    cloudflared_config_file: Path
    cloudflared_container: str
    tunnel_id: str
    port: int
    data_dir: Path


def load_settings(env_file: Path | None = None) -> Settings:
    env_path = env_file if env_file is not None else PROJECT_ROOT / ".env"
    file_values = dotenv_values(env_path) if env_path.exists() else {}

    def value(name: str, default: str = "") -> str:
        return str(os.environ.get(name, file_values.get(name, default)))

    cf_api_token = value("CF_API_TOKEN")
    panel_setup_token = value("PANEL_SETUP_TOKEN")
    if not cf_api_token:
        raise ConfigError("CF_API_TOKEN is required")
    if not panel_setup_token:
        raise ConfigError("PANEL_SETUP_TOKEN is required")

    try:
        port = int(value("PORT", "8066"))
    except ValueError as exc:
        raise ConfigError("PORT must be an integer") from exc

    data_dir_raw = value("DATA_DIR")
    data_dir = Path(data_dir_raw) if data_dir_raw else PROJECT_ROOT / "data"
    if not data_dir.is_absolute():
        data_dir = PROJECT_ROOT / data_dir

    return Settings(
        cf_api_token=cf_api_token,
        cf_zone_name=value("CF_ZONE_NAME", "685881.xyz"),
        panel_setup_token=panel_setup_token,
        cloudflared_project_dir=Path(
            value("CLOUDFLARED_PROJECT_DIR", "/vol1/1000/docker/cloudflared-manager")
        ),
        cloudflared_compose_file=Path(
            value(
                "CLOUDFLARED_COMPOSE_FILE",
                "/vol1/1000/docker/cloudflared-manager/docker-compose.ghcr.yml",
            )
        ),
        cloudflared_config_file=Path(
            value(
                "CLOUDFLARED_CONFIG_FILE",
                "/vol1/1000/docker/cloudflared-manager/cloudflared/config.yml",
            )
        ),
        cloudflared_container=value("CLOUDFLARED_CONTAINER", "cloudflared"),
        tunnel_id=value(
            "TUNNEL_ID", "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7"
        ),
        port=port,
        data_dir=data_dir,
    )

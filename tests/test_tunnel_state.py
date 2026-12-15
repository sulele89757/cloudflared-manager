import json
from pathlib import Path

import pytest

from app.tunnel_state import (
    TUNNEL_CONFIG_TEMPLATE,
    ensure_config,
    load_tunnel_status,
)


TUNNEL_ID = "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7"
CRED_PATH = f"/etc/cloudflared/{TUNNEL_ID}.json"


@pytest.fixture
def write_credentials(tmp_path: Path):
    def write(tunnel_id: str) -> Path:
        path = tmp_path / f"{tunnel_id}.json"
        path.write_text(
            json.dumps({"TunnelID": tunnel_id, "AccountTag": "acct"}), encoding="utf-8"
        )
        return path

    return write


@pytest.fixture
def write_config(tmp_path: Path):
    def write(tunnel_value: str, credentials_file: str) -> Path:
        path = tmp_path / "config.yml"
        path.write_text(
            f"tunnel: {tunnel_value}\n"
            f"credentials-file: {credentials_file}\n"
            "ingress:\n  - service: http_status:404\n",
            encoding="utf-8",
        )
        return path

    return write


def test_status_ready_when_all_ids_match(write_credentials, write_config):
    credentials_path = write_credentials(TUNNEL_ID)
    config_path = write_config(TUNNEL_ID, CRED_PATH)

    status = load_tunnel_status(config_path, credentials_path, TUNNEL_ID)

    assert status.ready is True
    assert status.reason == ""
    assert status.config_exists is True
    assert status.credentials_exists is True


def test_status_blocks_when_config_tunnel_mismatch(write_credentials, write_config):
    credentials_path = write_credentials(TUNNEL_ID)
    config_path = write_config("other-uuid", CRED_PATH)

    status = load_tunnel_status(config_path, credentials_path, TUNNEL_ID)

    assert status.ready is False
    assert "tunnel" in status.reason.lower()


def test_status_blocks_when_credentials_id_mismatch(write_credentials, write_config):
    credentials_path = write_credentials("other-uuid")
    config_path = write_config(TUNNEL_ID, CRED_PATH)

    status = load_tunnel_status(config_path, credentials_path, TUNNEL_ID)

    assert status.ready is False
    assert "凭据" in status.reason


def test_ensure_config_does_not_create_without_credentials(tmp_path: Path):
    config_path = tmp_path / "config.yml"
    credentials_path = tmp_path / f"{TUNNEL_ID}.json"

    status = ensure_config(config_path, credentials_path, TUNNEL_ID)

    assert config_path.exists() is False
    assert status.ready is False
    assert status.credentials_exists is False


def test_ensure_config_creates_minimal_template(tmp_path: Path, write_credentials):
    credentials_path = write_credentials(TUNNEL_ID)
    config_path = tmp_path / "config.yml"

    status = ensure_config(config_path, credentials_path, TUNNEL_ID)
    text = config_path.read_text(encoding="utf-8")

    assert f"tunnel: {TUNNEL_ID}" in text
    assert f"credentials-file: {CRED_PATH}" in text
    assert "- service: http_status:404" in text
    assert TUNNEL_CONFIG_TEMPLATE
    assert status.ready is True

from pathlib import Path

from ruamel.yaml import YAML


COMPOSE = Path("docker-compose.ghcr.yml")


def test_ghcr_compose_exists_and_uses_ghcr_image():
    assert COMPOSE.is_file()
    text = COMPOSE.read_text(encoding="utf-8")
    assert "build:" not in text
    assert "${CLOUDFLARED_MANAGER_IMAGE:-ghcr.io/sulele89757/cloudflared-manager}" in text
    assert ":${CLOUDFLARED_MANAGER_IMAGE_TAG:-latest}" in text


def test_ghcr_compose_keeps_required_mounts_and_ports():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "/var/run/docker.sock:/var/run/docker.sock" in text
    assert "./cloudflared:/app/cloudflared:rw" in text
    assert "./data:/app/data" in text
    # The GHCR compose intentionally publishes the manager port on all interfaces.
    assert '- "8066:8066"' in text
    assert "CLOUDFLARED_PROJECT_DIR" not in text


def test_ghcr_compose_is_valid_yaml():
    data = YAML(typ="safe").load(COMPOSE.read_text(encoding="utf-8"))
    service = data["services"]["cloudflared-manager"]
    assert service["restart"] == "unless-stopped"
    assert service["env_file"] == ".env"
    assert service["user"] == "0:0"

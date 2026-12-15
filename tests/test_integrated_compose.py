from pathlib import Path

from ruamel.yaml import YAML


def load_compose(name: str) -> dict:
    return YAML(typ="safe").load(Path(name).read_text(encoding="utf-8"))


def test_ghcr_compose_has_manager_and_cloudflared():
    data = load_compose("docker-compose.ghcr.yml")
    services = data["services"]
    assert "cloudflared-manager" in services
    assert "cloudflared" in services
    assert services["cloudflared"]["container_name"] == "cloudflared"


def test_local_compose_has_manager_and_cloudflared():
    data = load_compose("docker-compose.yml")
    services = data["services"]
    assert "cloudflared-manager" in services
    assert "cloudflared" in services


def test_manager_mounts_project_dir_at_same_path():
    text = Path("docker-compose.ghcr.yml").read_text(encoding="utf-8")
    assert "./cloudflared:/app/cloudflared:rw" in text
    assert "CLOUDFLARED_PROJECT_DIR" not in text


def test_cloudflared_does_not_depend_on_manager():
    for name in ("docker-compose.yml", "docker-compose.ghcr.yml"):
        cloudflared = load_compose(name)["services"]["cloudflared"]
        assert "depends_on" not in cloudflared


def test_cloudflared_uses_project_config():
    text = Path("docker-compose.ghcr.yml").read_text(encoding="utf-8")
    assert "./cloudflared:/etc/cloudflared:ro" in text
    assert "host.docker.internal:host-gateway" in text

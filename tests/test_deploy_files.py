from pathlib import Path


def test_compose_mounts_cloudflared_and_docker_socket():
    text = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert "/var/run/docker.sock:/var/run/docker.sock" in text
    assert "./data:/app/data" in text
    assert "CLOUDFLARED_CONFIG_FILE" in text
    assert "env_file: .env" in text


def test_dockerfile_uses_factory():
    text = Path("Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12-alpine" in text
    assert "app.main:create_app" in text
    assert "--factory" in text

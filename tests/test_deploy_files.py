from pathlib import Path


def test_compose_mounts_cloudflared_and_docker_socket():
    text = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert "/var/run/docker.sock:/var/run/docker.sock" in text
    assert "./data:/app/data" in text
    assert "./cloudflared:/app/cloudflared:rw" in text
    assert "env_file: .env" in text
    assert "CLOUDFLARED_PROJECT_DIR" not in text


def test_dockerfile_uses_factory():
    text = Path("Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12-alpine" in text
    assert "app.main:create_app" in text
    assert "--factory" in text


def test_env_example_has_no_directory_variables():
    text = Path(".env.example").read_text(encoding="utf-8")
    assert "CF_API_TOKEN=" in text
    assert "PANEL_SETUP_TOKEN=" in text
    assert "TUNNEL_ID=" in text
    for name in [
        "CLOUDFLARED_PROJECT_DIR",
        "CLOUDFLARED_COMPOSE_FILE",
        "CLOUDFLARED_CONFIG_FILE",
        "CLOUDFLARED_CONTAINER",
    ]:
        assert name not in text


def test_deploy_doc_uses_minimal_env():
    text = Path("docs/DEPLOY.md").read_text(encoding="utf-8")
    for name in [
        "CLOUDFLARED_PROJECT_DIR",
        "CLOUDFLARED_COMPOSE_FILE",
        "CLOUDFLARED_CONFIG_FILE",
        "CLOUDFLARED_CONTAINER",
    ]:
        assert name not in text

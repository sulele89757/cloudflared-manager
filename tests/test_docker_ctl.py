import subprocess
from pathlib import Path

from app.docker_ctl import DockerController


def test_recreate_uses_fixed_command(monkeypatch):
    compose_file = Path("/srv/other/docker-compose.yml")
    captured = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        return subprocess.CompletedProcess(args, 0, "recreated\n", "")

    monkeypatch.setattr("app.docker_ctl.subprocess.run", fake_run)
    ctl = DockerController(compose_file, "other-tunnel")

    result = ctl.recreate()

    assert result.ok is True
    assert captured["args"] == [
        "docker",
        "compose",
        "-f",
        str(compose_file),
        "up",
        "-d",
        "--force-recreate",
        "cloudflared",
    ]


def test_is_running_true_for_true_output(monkeypatch):
    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, "true\n", "")

    monkeypatch.setattr("app.docker_ctl.subprocess.run", fake_run)
    ctl = DockerController(Path("docker-compose.yml"), "other-tunnel")
    assert ctl.is_running() is True


def test_is_running_false_for_nonzero_exit(monkeypatch):
    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, "", "no such container")

    monkeypatch.setattr("app.docker_ctl.subprocess.run", fake_run)
    ctl = DockerController(Path("docker-compose.yml"), "other-tunnel")
    assert ctl.is_running() is False

from pathlib import Path

from app.cloudflare_api import DnsSnapshot
from app.config_editor import Route
from app.docker_ctl import CommandResult
from app.operations import OperationService


CONFIG = """tunnel: 1187d18f
ingress:
  - hostname: old.685881.xyz
    service: http://host.docker.internal:1
  - hostname: ban.685881.xyz
    service: http://host.docker.internal:9898
  - service: http_status:404
"""


TARGET = "1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7.cfargotunnel.com"


class FakeCF:
    def __init__(self):
        self.ensure_calls = []
        self.delete_calls = []
        self.restore_calls = []

    def ensure_cname(self, hostname, target):
        self.ensure_calls.append((hostname, target))
        return DnsSnapshot([])

    def delete_managed_cname(self, hostname, target):
        self.delete_calls.append((hostname, target))
        return DnsSnapshot([])

    def restore(self, hostname, snapshot):
        self.restore_calls.append((hostname, snapshot))


class FailingCF(FakeCF):
    def ensure_cname(self, hostname, target):
        raise RuntimeError("dns down")


class FakeDocker:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = 0

    def recreate(self):
        self.calls += 1
        return CommandResult(self.ok, "", "boom" if not self.ok else "", 0 if self.ok else 1)


def make_service(tmp_path: Path, cf=None, docker=None):
    config_path = tmp_path / "config.yml"
    config_path.write_text(CONFIG, encoding="utf-8")
    return OperationService(
        config_path=config_path,
        cf=cf or FakeCF(),
        docker=docker or FakeDocker(),
        journal_dir=tmp_path / "journal",
        tunnel_target=TARGET,
    )


def test_plan_add_has_three_actions(tmp_path):
    service = make_service(tmp_path)
    plan = service.plan_add(Route("etf.685881.xyz", "http://host.docker.internal:18880", {}))
    assert [a.kind for a in plan.actions] == ["dns", "config", "docker"]


def test_plan_update_migrates_old_hostname(tmp_path):
    service = make_service(tmp_path)
    plan = service.plan_update(
        "old.685881.xyz",
        Route("new.685881.xyz", "http://host.docker.internal:2", {}),
    )
    assert "old.685881.xyz" in plan.actions[0].description
    assert "new.685881.xyz" in plan.actions[1].description
    assert service.execute(plan).ok is True
    result_text = service.config_path.read_text(encoding="utf-8")
    assert "old.685881.xyz" not in result_text
    assert "new.685881.xyz" in result_text


def test_dns_failure_does_not_write_config(tmp_path):
    service = make_service(tmp_path, cf=FailingCF())
    plan = service.plan_add(Route("x.685881.xyz", "http://host.docker.internal:1", {}))
    result = service.execute(plan)
    assert result.ok is False
    assert result.state == "DNS_FAILED"
    assert service.config_path.read_text(encoding="utf-8") == CONFIG


def test_docker_failure_state(tmp_path):
    service = make_service(tmp_path, docker=FakeDocker(ok=False))
    plan = service.plan_add(Route("x.685881.xyz", "http://host.docker.internal:1", {}))
    result = service.execute(plan)
    assert result.state == "CONFIG_APPLIED_RECREATE_FAILED"
    assert "x.685881.xyz" in service.config_path.read_text(encoding="utf-8")


def test_rollback_last_restores_config_and_recreates(tmp_path):
    cf = FakeCF()
    docker = FakeDocker()
    service = make_service(tmp_path, cf=cf, docker=docker)
    plan = service.plan_add(Route("x.685881.xyz", "http://host.docker.internal:1", {}))
    assert service.execute(plan).ok is True

    assert service.rollback_last().ok is True
    assert service.config_path.read_text(encoding="utf-8") == CONFIG
    assert docker.calls == 2
    assert cf.restore_calls


def test_delete_plan_deletes_dns_and_config(tmp_path):
    service = make_service(tmp_path)
    plan = service.plan_delete("ban.685881.xyz")
    assert [a.kind for a in plan.actions] == ["dns", "config", "docker"]
    assert service.execute(plan).ok is True
    assert "ban.685881.xyz" not in service.config_path.read_text(encoding="utf-8")

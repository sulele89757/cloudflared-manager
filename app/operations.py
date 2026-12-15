from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .audit import AuditLog
from .cloudflare_api import DnsRecord, DnsSnapshot
from .config_editor import Route, delete_route, rename_route, upsert_route
from .docker_ctl import CommandResult


@dataclass(frozen=True)
class PlanAction:
    kind: str
    description: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class Plan:
    actions: list[PlanAction]
    before_config: str


@dataclass(frozen=True)
class OperationResult:
    ok: bool
    state: str
    message: str


class OperationService:
    def __init__(
        self,
        config_path: Path,
        cf: Any,
        docker: Any,
        journal_dir: Path,
        tunnel_target: str,
        audit: AuditLog | None = None,
    ) -> None:
        self.config_path = config_path
        self.cf = cf
        self.docker = docker
        self.journal_dir = journal_dir
        self.tunnel_target = tunnel_target
        self.audit = audit or AuditLog(journal_dir / "audit.log")

    def _current_text(self) -> str:
        return self.config_path.read_text(encoding="utf-8")

    def plan_add(self, route: Route) -> Plan:
        before = self._current_text()
        after = upsert_route(before, route)
        return Plan(
            actions=[
                PlanAction(
                    "dns",
                    f"创建或修复 DNS CNAME {route.hostname} -> {self.tunnel_target}",
                    {"op": "ensure", "hostname": route.hostname, "target": self.tunnel_target},
                ),
                PlanAction(
                    "config",
                    f"写入 ingress 规则 {route.hostname} -> {route.service}",
                    {"text": after},
                ),
                PlanAction("docker", "重建 cloudflared 容器", {}),
            ],
            before_config=before,
        )

    def plan_update(self, old_hostname: str, route: Route) -> Plan:
        before = self._current_text()
        if old_hostname == route.hostname:
            after = upsert_route(before, route)
        else:
            after = rename_route(
                before, old_hostname, route.hostname, route.service
            )
        actions: list[PlanAction] = []
        if old_hostname != route.hostname:
            actions.append(
                PlanAction(
                    "dns",
                    f"删除旧 DNS CNAME {old_hostname}",
                    {
                        "op": "delete",
                        "hostname": old_hostname,
                        "target": self.tunnel_target,
                    },
                )
            )
        actions.extend(
            [
                PlanAction(
                    "dns",
                    f"创建或修复 DNS CNAME {route.hostname} -> {self.tunnel_target}",
                    {
                        "op": "ensure",
                        "hostname": route.hostname,
                        "target": self.tunnel_target,
                    },
                ),
                PlanAction(
                    "config",
                    f"更新 ingress 规则 {route.hostname} -> {route.service}",
                    {"text": after},
                ),
                PlanAction("docker", "重建 cloudflared 容器", {}),
            ]
        )
        return Plan(actions=actions, before_config=before)

    def plan_delete(self, hostname: str) -> Plan:
        before = self._current_text()
        after = delete_route(before, hostname)
        return Plan(
            actions=[
                PlanAction(
                    "dns",
                    f"删除 DNS CNAME {hostname}",
                    {"op": "delete", "hostname": hostname, "target": self.tunnel_target},
                ),
                PlanAction(
                    "config", f"删除 ingress 规则 {hostname}", {"text": after}
                ),
                PlanAction("docker", "重建 cloudflared 容器", {}),
            ],
            before_config=before,
        )

    def execute(self, plan: Plan) -> OperationResult:
        self.journal_dir.mkdir(parents=True, exist_ok=True)
        journal_path = self.journal_dir / f"journal-{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}.json"
        backup_dir = self.journal_dir.parent / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_path = backup_dir / f"config.yml.bak-{journal_path.stem}"
        backup_path.write_text(plan.before_config, encoding="utf-8")
        journal: dict[str, Any] = {
            "before_config": plan.before_config,
            "backup_path": str(backup_path),
            "dns_snapshots": [],
            "actions": [asdict(action) for action in plan.actions],
            "status": "running",
        }
        self._write_journal(journal_path, journal)
        current_kind = "start"

        try:
            for action in plan.actions:
                current_kind = action.kind
                if action.kind == "dns":
                    payload = action.payload
                    if payload["op"] == "ensure":
                        snapshot = self.cf.ensure_cname(payload["hostname"], payload["target"])
                    else:
                        snapshot = self.cf.delete_managed_cname(
                            payload["hostname"], payload["target"]
                        )
                    journal["dns_snapshots"].append(
                        {
                            "hostname": payload["hostname"],
                            "records": [asdict(record) for record in snapshot.records],
                        }
                    )
                elif action.kind == "config":
                    self.config_path.write_text(action.payload["text"], encoding="utf-8")
                elif action.kind == "docker":
                    result: CommandResult = self.docker.recreate()
                    if not result.ok:
                        journal["status"] = "CONFIG_APPLIED_RECREATE_FAILED"
                        self._write_journal(journal_path, journal)
                        self.audit.append("execute_failed", action.description)
                        return OperationResult(
                            False,
                            "CONFIG_APPLIED_RECREATE_FAILED",
                            result.stderr or "docker recreate failed",
                        )

            journal["status"] = "ok"
            self._write_journal(journal_path, journal)
            self.audit.append("execute_ok", f"{len(plan.actions)} actions")
            return OperationResult(True, "OK", "operation completed")
        except Exception as exc:
            for snapshot in reversed(journal["dns_snapshots"]):
                self.cf.restore(
                    snapshot["hostname"],
                    DnsSnapshot(records=[DnsRecord(**item) for item in snapshot["records"]]),
                )
            self.config_path.write_text(plan.before_config, encoding="utf-8")
            state = {
                "dns": "DNS_FAILED",
                "config": "CONFIG_FAILED",
                "docker": "DOCKER_FAILED",
            }.get(current_kind, "FAILED")
            journal["status"] = state
            self._write_journal(journal_path, journal)
            self.audit.append("execute_failed", str(exc)[:200])
            return OperationResult(False, state, str(exc)[:200])

    def rollback_last(self) -> OperationResult:
        journals = sorted(self.journal_dir.glob("journal-*.json"))
        if not journals:
            return OperationResult(False, "NO_JOURNAL", "no operation to roll back")
        journal_path = journals[-1]
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        self.config_path.write_text(journal["before_config"], encoding="utf-8")
        for snapshot in reversed(journal.get("dns_snapshots", [])):
            self.cf.restore(
                snapshot["hostname"],
                DnsSnapshot(records=[DnsRecord(**item) for item in snapshot["records"]]),
            )
        result: CommandResult = self.docker.recreate()
        if not result.ok:
            self.audit.append("rollback_failed", result.stderr)
            return OperationResult(False, "ROLLBACK_RECREATE_FAILED", result.stderr)
        self.audit.append("rollback_ok", journal_path.name)
        return OperationResult(True, "OK", "rollback completed")

    @staticmethod
    def _write_journal(path: Path, journal: dict[str, Any]) -> None:
        path.write_text(json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8")

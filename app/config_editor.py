from __future__ import annotations

from dataclasses import dataclass
from io import StringIO
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap


class ConfigValidationError(ValueError):
    """Raised when config.yml structure is unsafe for the manager."""


@dataclass
class Route:
    hostname: str
    service: str
    raw: dict[str, Any]


def _yaml() -> YAML:
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    return yaml


def _load(text: str) -> CommentedMap:
    data = _yaml().load(text)
    if data is None:
        return CommentedMap()
    if not isinstance(data, dict):
        raise ConfigValidationError("config root must be a mapping")
    return data


def _dump(data: CommentedMap) -> str:
    buffer = StringIO()
    _yaml().dump(data, buffer)
    return buffer.getvalue()


def _ingress(data: CommentedMap) -> list[Any]:
    ingress = data.get("ingress")
    if not isinstance(ingress, list):
        raise ConfigValidationError("ingress must be a list")
    return ingress


def _catch_all_index(ingress: list[Any]) -> int | None:
    for index, rule in enumerate(ingress):
        if isinstance(rule, dict) and not rule.get("hostname"):
            return index
    return None


def parse_routes(text: str) -> list[Route]:
    routes: list[Route] = []
    for rule in _ingress(_load(text)):
        if not isinstance(rule, dict):
            continue
        hostname = rule.get("hostname")
        if not isinstance(hostname, str) or not hostname:
            continue
        routes.append(
            Route(
                hostname=hostname,
                service=str(rule.get("service", "")),
                raw=dict(rule),
            )
        )
    return routes


def rename_route(text: str, old_hostname: str, new_hostname: str, service: str) -> str:
    data = _load(text)
    ingress = _ingress(data)

    existing: dict[str, Any] | None = None
    kept: list[Any] = []
    for rule in ingress:
        if (
            isinstance(rule, dict)
            and str(rule.get("hostname", "")) == old_hostname
            and existing is None
        ):
            existing = rule
            continue
        kept.append(rule)

    if existing is None:
        raise ConfigValidationError(f"hostname not found: {old_hostname}")

    new_rule = existing
    new_rule["hostname"] = new_hostname
    new_rule["service"] = service
    insert_at = _catch_all_index(kept)
    if insert_at is None:
        insert_at = len(kept)
    kept.insert(insert_at, new_rule)
    data["ingress"] = kept
    result = _dump(data)
    validate_config_text(result)
    return result


def validate_config_text(text: str) -> None:
    ingress = _ingress(_load(text))
    seen: set[str] = set()
    catch_all = _catch_all_index(ingress)

    for index, rule in enumerate(ingress):
        if not isinstance(rule, dict):
            raise ConfigValidationError(f"ingress rule {index} must be a mapping")
        hostname = rule.get("hostname")
        if not hostname:
            continue
        hostname = str(hostname)
        if hostname in seen:
            raise ConfigValidationError(f"duplicate hostname: {hostname}")
        seen.add(hostname)

    if catch_all is None:
        raise ConfigValidationError("missing catch-all ingress rule")
    if catch_all != len(ingress) - 1:
        raise ConfigValidationError("catch-all ingress rule must be last")
    catch_all_rule = ingress[catch_all]
    if str(catch_all_rule.get("service", "")) != "http_status:404":
        raise ConfigValidationError("catch-all ingress service must be http_status:404")


def upsert_route(text: str, route: Route) -> str:
    data = _load(text)
    ingress = _ingress(data)

    existing: dict[str, Any] | None = None
    kept: list[Any] = []
    for rule in ingress:
        if isinstance(rule, dict) and str(rule.get("hostname", "")) == route.hostname:
            if existing is None:
                existing = rule
            continue
        kept.append(rule)

    if existing is not None:
        new_rule = existing
    else:
        new_rule = CommentedMap()
        for key, value in route.raw.items():
            new_rule[key] = value
    new_rule["hostname"] = route.hostname
    new_rule["service"] = route.service

    insert_at = _catch_all_index(kept)
    if insert_at is None:
        insert_at = len(kept)
    kept.insert(insert_at, new_rule)
    data["ingress"] = kept
    result = _dump(data)
    validate_config_text(result)
    return result


def delete_route(text: str, hostname: str) -> str:
    data = _load(text)
    ingress = _ingress(data)
    data["ingress"] = [
        rule
        for rule in ingress
        if not (isinstance(rule, dict) and str(rule.get("hostname", "")) == hostname)
    ]
    result = _dump(data)
    validate_config_text(result)
    return result

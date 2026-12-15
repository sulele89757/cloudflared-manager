from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError


TUNNEL_CONFIG_TEMPLATE = """tunnel: {tunnel_id}
credentials-file: {credentials_file}
protocol: quic

ingress:
  - service: http_status:404
"""


@dataclass(frozen=True)
class TunnelStatus:
    ready: bool
    reason: str
    tunnel_id: str
    config_exists: bool
    credentials_exists: bool


def _blocked(
    reason: str, tunnel_id: str, config_exists: bool, credentials_exists: bool
) -> TunnelStatus:
    return TunnelStatus(False, reason, tunnel_id, config_exists, credentials_exists)


def _load_credentials(credentials_path: Path, tunnel_id: str) -> tuple[bool, str]:
    try:
        payload = json.loads(credentials_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "无法读取隧道凭据 JSON"
    if not isinstance(payload, dict):
        return False, "凭据 JSON 根节点必须是对象"
    credentials_tunnel_id = str(payload.get("TunnelID", ""))
    if credentials_tunnel_id != tunnel_id:
        return False, "凭据 TunnelID 与 TUNNEL_ID 不一致"
    return True, ""


def _load_config(config_path: Path, tunnel_id: str) -> tuple[bool, str]:
    try:
        data: Any = YAML(typ="safe").load(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, YAMLError):
        return False, "无法读取 cloudflared config.yml"
    if not isinstance(data, dict):
        return False, "config.yml 根节点必须是映射"
    config_tunnel_id = str(data.get("tunnel", ""))
    expected_credentials_file = f"/etc/cloudflared/{tunnel_id}.json"
    config_credentials_file = str(data.get("credentials-file", ""))
    if config_tunnel_id != tunnel_id:
        return False, "config.yml 的 tunnel 与 TUNNEL_ID 不一致"
    if config_credentials_file != expected_credentials_file:
        return False, "config.yml 的 credentials-file 与 TUNNEL_ID 不一致"
    return True, ""


def load_tunnel_status(
    config_path: Path, credentials_path: Path, tunnel_id: str
) -> TunnelStatus:
    config_exists = config_path.is_file()
    credentials_exists = credentials_path.is_file()

    if not credentials_exists:
        return _blocked("隧道凭据文件不存在", tunnel_id, config_exists, False)
    credentials_ok, reason = _load_credentials(credentials_path, tunnel_id)
    if not credentials_ok:
        return _blocked(reason, tunnel_id, config_exists, True)
    if not config_exists:
        return _blocked("cloudflared config.yml 不存在", tunnel_id, False, True)
    config_ok, reason = _load_config(config_path, tunnel_id)
    if not config_ok:
        return _blocked(reason, tunnel_id, True, True)
    return TunnelStatus(True, "", tunnel_id, True, True)


def ensure_config(
    config_path: Path, credentials_path: Path, tunnel_id: str
) -> TunnelStatus:
    status = load_tunnel_status(config_path, credentials_path, tunnel_id)
    if status.ready or config_path.exists():
        return status

    credentials_ok, _ = _load_credentials(credentials_path, tunnel_id)
    if not credentials_ok:
        return status

    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(
            TUNNEL_CONFIG_TEMPLATE.format(
                tunnel_id=tunnel_id,
                credentials_file=f"/etc/cloudflared/{tunnel_id}.json",
            ),
            encoding="utf-8",
        )
    except OSError:
        return _blocked("无法写入 cloudflared config.yml", tunnel_id, False, True)
    return load_tunnel_status(config_path, credentials_path, tunnel_id)

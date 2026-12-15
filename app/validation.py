from __future__ import annotations

import re


class HostnameValidationError(ValueError):
    """Raised when a hostname is not a precise subdomain of the managed zone."""


LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def validate_managed_hostname(hostname: str, zone_name: str) -> str:
    name = hostname.strip().rstrip(".").lower()
    zone = zone_name.strip().rstrip(".").lower()
    if not name or "*" in name:
        raise HostnameValidationError("hostname must be an exact non-wildcard name")
    if not name.endswith(f".{zone}"):
        raise HostnameValidationError(f"hostname must be inside {zone}")
    left = name[: -(len(zone) + 1)]
    if not left:
        raise HostnameValidationError("zone root is not a managed hostname")
    for label in left.split("."):
        if not LABEL_RE.match(label):
            raise HostnameValidationError("hostname contains an invalid label")
    return name

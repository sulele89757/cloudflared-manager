from __future__ import annotations

from dataclasses import dataclass

import httpx


API_BASE = "https://api.cloudflare.com/client/v4"


class CloudflareApiError(RuntimeError):
    """Raised when Cloudflare API returns an unsuccessful response."""


class DnsConflictError(ValueError):
    """Raised when an existing DNS record cannot be safely managed."""


@dataclass(frozen=True)
class DnsRecord:
    id: str
    name: str
    type: str
    content: str
    proxied: bool
    ttl: int


@dataclass(frozen=True)
class DnsSnapshot:
    records: list[DnsRecord]


class CloudflareClient:
    def __init__(
        self, zone_name: str, token: str, client: httpx.Client | None = None
    ) -> None:
        self._zone_name = zone_name
        self._client = client or httpx.Client(
            base_url=API_BASE,
            headers={"Authorization": f"Bearer {token}"},
            timeout=15.0,
        )
        if client is not None:
            client.base_url = httpx.URL(API_BASE)
            client.headers["Authorization"] = f"Bearer {token}"

    def _request(self, method: str, path: str, **kwargs) -> dict:
        response = self._client.request(method, path, **kwargs)
        response.raise_for_status()
        payload = response.json()
        if not payload.get("success", False):
            errors = payload.get("errors") or []
            message = errors[0].get("message") if errors else "Cloudflare API error"
            raise CloudflareApiError(str(message))
        return payload

    def find_zone_id(self) -> str:
        payload = self._request("GET", "/zones", params={"name": self._zone_name})
        zones = payload.get("result") or []
        if not zones:
            raise CloudflareApiError(f"zone not found: {self._zone_name}")
        return str(zones[0]["id"])

    def get_records(self, hostname: str) -> list[DnsRecord]:
        zone_id = self.find_zone_id()
        payload = self._request(
            "GET", f"/zones/{zone_id}/dns_records", params={"name": hostname}
        )
        return [
            DnsRecord(
                id=str(item.get("id", "")),
                name=str(item.get("name", hostname)),
                type=str(item.get("type", "")),
                content=str(item.get("content", "")),
                proxied=bool(item.get("proxied", False)),
                ttl=int(item.get("ttl", 1)),
            )
            for item in payload.get("result") or []
        ]

    def ensure_cname(self, hostname: str, target: str) -> DnsSnapshot:
        zone_id = self.find_zone_id()
        records = self.get_records(hostname)
        snapshot = DnsSnapshot(records=records)

        if not records:
            self._request(
                "POST",
                f"/zones/{zone_id}/dns_records",
                json={
                    "name": hostname,
                    "type": "CNAME",
                    "content": target,
                    "proxied": True,
                    "ttl": 1,
                },
            )
            return snapshot

        if len(records) == 1:
            record = records[0]
            if record.type != "CNAME":
                raise DnsConflictError(f"hostname has a {record.type} record")
            if record.content == target and record.proxied:
                return snapshot
            self._request(
                "PATCH",
                f"/zones/{zone_id}/dns_records/{record.id}",
                json={"content": target, "proxied": True, "ttl": 1},
            )
            return snapshot

        raise DnsConflictError("hostname has multiple DNS records")

    def delete_managed_cname(self, hostname: str, target: str) -> DnsSnapshot:
        zone_id = self.find_zone_id()
        records = self.get_records(hostname)
        snapshot = DnsSnapshot(records=records)
        if not records:
            return snapshot
        if len(records) != 1:
            raise DnsConflictError("hostname has multiple DNS records")
        record = records[0]
        if record.type != "CNAME" or record.content != target:
            raise DnsConflictError("DNS record is not managed by this tunnel")
        self._request("DELETE", f"/zones/{zone_id}/dns_records/{record.id}")
        return snapshot

    def restore(self, hostname: str, snapshot: DnsSnapshot) -> None:
        zone_id = self.find_zone_id()
        current = self.get_records(hostname)
        for record in current:
            self._request("DELETE", f"/zones/{zone_id}/dns_records/{record.id}")
        for record in snapshot.records:
            self._request(
                "POST",
                f"/zones/{zone_id}/dns_records",
                json={
                    "name": record.name,
                    "type": record.type,
                    "content": record.content,
                    "proxied": record.proxied,
                    "ttl": record.ttl,
                },
            )

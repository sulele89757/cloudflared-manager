import json

import httpx
import pytest

from app.cloudflare_api import (
    CloudflareApiError,
    CloudflareClient,
    DnsConflictError,
    DnsRecord,
    DnsSnapshot,
)


ZONE_RESPONSE = {
    "success": True,
    "result": [{"id": "zone1", "name": "685881.xyz"}],
    "errors": [],
    "messages": [],
}


def make_client(handler):
    return CloudflareClient(
        "685881.xyz", "token", client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_ensure_cname_creates_proxied_record():
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path == "/client/v4/zones" and request.method == "GET":
            return httpx.Response(200, json=ZONE_RESPONSE)
        if request.url.path == "/client/v4/zones/zone1/dns_records" and request.method == "GET":
            return httpx.Response(200, json={"success": True, "result": [], "errors": []})
        if request.url.path == "/client/v4/zones/zone1/dns_records" and request.method == "POST":
            return httpx.Response(201, json={"success": True, "result": {"id": "r1"}})
        raise AssertionError(f"unexpected request: {request.method} {request.url.path}")

    client = make_client(handler)
    client.ensure_cname("etf.685881.xyz", "1187d18f.cfargotunnel.com")

    post = next(r for r in calls if r.method == "POST")
    payload = json.loads(post.read())
    assert payload == {
        "name": "etf.685881.xyz",
        "type": "CNAME",
        "content": "1187d18f.cfargotunnel.com",
        "proxied": True,
        "ttl": 1,
    }


def test_ensure_cname_refuses_a_record():
    def handler(request):
        if request.url.path == "/client/v4/zones":
            return httpx.Response(200, json=ZONE_RESPONSE)
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": [
                    {"id": "a1", "name": "etf.685881.xyz", "type": "A", "content": "1.2.3.4", "proxied": False, "ttl": 1}
                ],
                "errors": [],
            },
        )

    with pytest.raises(DnsConflictError):
        make_client(handler).ensure_cname("etf.685881.xyz", "target.cfargotunnel.com")


def test_ensure_cname_updates_single_wrong_cname():
    updated = {}

    def handler(request):
        if request.url.path == "/client/v4/zones":
            return httpx.Response(200, json=ZONE_RESPONSE)
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": [
                        {"id": "r1", "name": "etf.685881.xyz", "type": "CNAME", "content": "old", "proxied": False, "ttl": 1}
                    ],
                    "errors": [],
                },
            )
        if request.method == "PATCH":
            updated.update(json.loads(request.read()))
            return httpx.Response(200, json={"success": True, "result": {"id": "r1"}})
        raise AssertionError(request.method)

    make_client(handler).ensure_cname("etf.685881.xyz", "new.cfargotunnel.com")
    assert updated["content"] == "new.cfargotunnel.com"
    assert updated["proxied"] is True


def test_delete_managed_cname_refuses_other_target():
    def handler(request):
        if request.url.path == "/client/v4/zones":
            return httpx.Response(200, json=ZONE_RESPONSE)
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": [
                    {"id": "r1", "name": "etf.685881.xyz", "type": "CNAME", "content": "other", "proxied": True, "ttl": 1}
                ],
                "errors": [],
            },
        )

    with pytest.raises(DnsConflictError):
        make_client(handler).delete_managed_cname("etf.685881.xyz", "our-target")


def test_restore_recreates_snapshot_records():
    created = []

    def handler(request):
        if request.url.path == "/client/v4/zones":
            return httpx.Response(200, json=ZONE_RESPONSE)
        if request.method == "GET":
            return httpx.Response(200, json={"success": True, "result": [], "errors": []})
        if request.method == "DELETE":
            return httpx.Response(200, json={"success": True, "result": {"id": "x"}})
        if request.method == "POST":
            created.append(request.read())
            return httpx.Response(201, json={"success": True, "result": {"id": "r2"}})
        raise AssertionError(request.method)

    snapshot_records = [
        DnsRecord("r1", "etf.685881.xyz", "CNAME", "old.cfargotunnel.com", True, 1)
    ]
    make_client(handler).restore(
        "etf.685881.xyz", DnsSnapshot(records=snapshot_records)
    )
    assert created

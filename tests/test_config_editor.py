import pytest

from app.config_editor import (
    ConfigValidationError,
    Route,
    delete_route,
    parse_routes,
    upsert_route,
    validate_config_text,
)


SAMPLE_CONFIG = """tunnel: 1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7
credentials-file: /etc/cloudflared/1187d18f-6ae0-41a1-bb0a-ba6df0b4e5c7.json
protocol: quic

ingress:
  - hostname: ban.685881.xyz
    service: http://host.docker.internal:9898
  - service: http_status:404
"""


SAMPLE_CONFIG_WITH_PATH = """tunnel: 1187d18f
ingress:
  - hostname: old.685881.xyz
    service: http://host.docker.internal:1
    path: ^/api
    originRequest:
      noTLSVerify: true
  - service: http_status:404
"""


SAMPLE_CONFIG_DUPLICATE = """tunnel: 1187d18f
ingress:
  - hostname: dup.685881.xyz
    service: http://host.docker.internal:1
  - hostname: dup.685881.xyz
    service: http://host.docker.internal:2
  - service: http_status:404
"""


def test_upsert_keeps_catch_all_last():
    result = upsert_route(
        SAMPLE_CONFIG,
        Route("wb.685881.xyz", "http://host.docker.internal:7864", {}),
    )
    lines = [line.strip() for line in result.splitlines() if line.strip()]
    assert lines[-1] == "- service: http_status:404"


def test_upsert_preserves_unknown_fields_on_edited_route():
    result = upsert_route(
        SAMPLE_CONFIG_WITH_PATH,
        Route(
            "old.685881.xyz",
            "http://host.docker.internal:2",
            {"path": "^/api", "originRequest": {"noTLSVerify": True}},
        ),
    )
    assert "path: ^/api" in result
    assert "noTLSVerify: true" in result
    assert "http://host.docker.internal:2" in result


def test_delete_route_removes_hostname_but_keeps_others():
    result = delete_route(SAMPLE_CONFIG, "ban.685881.xyz")
    assert "ban.685881.xyz" not in result
    assert "- service: http_status:404" in result


def test_parse_routes_returns_hostname_and_service():
    routes = parse_routes(SAMPLE_CONFIG)
    assert [(r.hostname, r.service) for r in routes] == [
        ("ban.685881.xyz", "http://host.docker.internal:9898")
    ]


def test_validate_rejects_duplicate_hostname():
    with pytest.raises(ConfigValidationError):
        validate_config_text(SAMPLE_CONFIG_DUPLICATE)

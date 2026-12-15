import re
from pathlib import Path

from tests.test_tailwind_build import _contrast_ratio

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (PROJECT_ROOT / relative).read_text(encoding="utf-8")


def test_service_url_can_wrap_and_break_anywhere():
    source = _read("app/static/tailwind.css").lower()
    script = _read("app/static/app.js")

    assert "overflow-wrap: anywhere" in source
    assert re.search(r"\.ledger-table tbody td:nth-child\(2\)\s*\{[^}]*white-space:\s*normal", source)
    assert "service-url" in script


def test_link_band_is_a_structural_diagram_not_a_live_status_group():
    html = _read("app/templates/index.html")

    assert 'role="group" aria-label="链路状态"' not in html
    assert 'role="img"' in html
    assert 'aria-label="链路结构：Cloudflare Edge → Tunnel → Local Port"' in html


def test_table_region_has_a_distinct_accessible_name():
    html = _read("app/templates/index.html")

    assert '<section aria-labelledby="routes-heading"' in html
    assert 'role="region" aria-label="路由表格滚动区域"' in html
    assert 'role="region" aria-labelledby="routes-caption"' not in html


def test_viewport_units_have_dvh_fallbacks():
    source = _read("app/static/tailwind.css")
    generated = _read("app/static/style.css")

    assert "min-block-size: 100vh;" in source
    assert "min-block-size: 100dvh;" in source
    assert "max-block-size: min(560px, 75vh);" in source
    assert "max-block-size: min(560px, 75dvh);" in source
    assert "100dvh" in generated


def test_placeholder_color_meets_wcag_aa_on_white():
    source = _read("app/static/tailwind.css")
    match = re.search(r"\.form-control::placeholder\s*\{[^}]*color:\s*(#[0-9a-fA-F]{6})", source)
    assert match, "placeholder color must be pinned in the input CSS"
    placeholder = match.group(1).lower()

    assert placeholder != "#94a3b8"
    ratio = _contrast_ratio(placeholder, "#ffffff")
    assert ratio >= 4.5, f"placeholder contrast is only {ratio:.2f}:1"

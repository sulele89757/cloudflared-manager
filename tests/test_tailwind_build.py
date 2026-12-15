import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_tailwind_build_inputs_exist():
    assert (PROJECT_ROOT / "tailwind.config.js").is_file()
    assert (PROJECT_ROOT / "app/static/tailwind.css").is_file()


def test_package_declares_reproducible_tailwind_build():
    package = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
    build = package["scripts"]["build"]

    assert "tailwindcss" in build
    assert "app/static/tailwind.css" in build
    assert "app/static/style.css" in build
    assert "tailwindcss" in package["devDependencies"]
    assert (PROJECT_ROOT / "package-lock.json").is_file()


def test_committed_stylesheet_is_generated_by_tailwind_and_has_no_external_assets():
    stylesheet = (PROJECT_ROOT / "app/static/style.css").read_text(encoding="utf-8")

    assert stylesheet.strip(), "app/static/style.css must not be empty"
    assert "--tw-ring-offset-shadow" in stylesheet, "expected Tailwind-generated CSS"
    assert "fonts.googleapis.com" not in stylesheet
    assert not re.search(r"@import\s+url\(", stylesheet)


def test_templates_reference_the_local_stylesheet():
    templates = list((PROJECT_ROOT / "app/templates").glob("*.html"))
    assert templates

    base = (PROJECT_ROOT / "app/templates/base.html").read_text(encoding="utf-8")
    assert 'href="/static/style.css"' in base

    for template in templates:
        content = template.read_text(encoding="utf-8")
        assert "cdn." not in content.lower()
        assert "fonts.googleapis.com" not in content.lower()


def test_node_modules_are_excluded_from_git_and_container_runtime():
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8").lower()
    dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8").lower()

    assert re.search(r"^node_modules/?$", gitignore, re.MULTILINE)
    assert "node_modules" not in dockerfile
    assert not re.search(r"\bfrom\s+node(?::|\s|$)", dockerfile)
    assert not re.search(r"\b(?:npm|npx|yarn|pnpm)\b", dockerfile)


PALETTE_TOKENS = (
    "#111827",
    "#f7f8fa",
    "#ffffff",
    "#f6821f",
    "#2f6fed",
    "#1b9c6b",
    "#c47a17",
    "#c43b54",
    "#d6455d",
)

# The minifier shortens #ffffff to #fff in the committed artifact.
GENERATED_PALETTE_TOKENS = tuple(
    "#fff" if token == "#ffffff" else token for token in PALETTE_TOKENS
)


def test_generated_css_contains_redesign_utilities():
    stylesheet = (PROJECT_ROOT / "app/static/style.css").read_text(encoding="utf-8")

    for selector in (".font-mono", ".bg-link", ".bg-signal", ".bg-state-ok"):
        assert selector in stylesheet, f"missing generated utility: {selector}"


def test_design_tokens_are_pinned_in_config_and_input_css():
    config = (PROJECT_ROOT / "tailwind.config.js").read_text(encoding="utf-8").lower()
    source = (PROJECT_ROOT / "app/static/tailwind.css").read_text(encoding="utf-8").lower()

    for token in PALETTE_TOKENS:
        assert token in config, f"Tailwind config must pin {token}"
        assert token in source, f"Tailwind input CSS must define {token}"

    assert "ui-monospace" in config
    assert "sfmono-regular" in config
    assert "--font-mono: ui-monospace, sfmono-regular" in source
    assert "fonts.googleapis.com" not in source


def test_tailwind_content_scan_covers_templates_and_app_js():
    config = (PROJECT_ROOT / "tailwind.config.js").read_text(encoding="utf-8")

    assert "./app/templates/**/*.html" in config
    assert "./app/static/app.js" in config


def test_generated_css_contains_pinned_palette_tokens():
    stylesheet = (PROJECT_ROOT / "app/static/style.css").read_text(encoding="utf-8").lower()

    for token in GENERATED_PALETTE_TOKENS:
        assert token in stylesheet, f"generated CSS is missing token {token}"


def _configured_danger_text_color() -> str:
    config = (PROJECT_ROOT / "tailwind.config.js").read_text(encoding="utf-8")
    match = re.search(r'\bdanger:\s*"(#[0-9A-Fa-f]{6})"', config)
    assert match, "Tailwind config must define state.danger"
    return match.group(1).lower()


def _relative_luminance(hex_color: str) -> float:
    channels = [int(hex_color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(foreground: str, background: str) -> float:
    lighter = max(_relative_luminance(foreground), _relative_luminance(background))
    darker = min(_relative_luminance(foreground), _relative_luminance(background))
    return (lighter + 0.05) / (darker + 0.05)


def test_danger_text_color_meets_wcag_aa_on_white():
    ratio = _contrast_ratio(_configured_danger_text_color(), "#ffffff")
    assert ratio >= 4.5, f"danger text contrast is only {ratio:.2f}:1"


def test_danger_text_usages_reference_the_aa_token():
    source = (PROJECT_ROOT / "app/static/tailwind.css").read_text(encoding="utf-8").lower()
    index = (PROJECT_ROOT / "app/templates/index.html").read_text(encoding="utf-8").lower()

    assert re.search(r"\.error\s*\{[^}]*color:\s*var\(--state-danger\)", source)
    assert re.search(
        r'button\[data-action="delete"\]\s*\{[^}]*color:\s*var\(--state-danger\)', source
    )
    confirm_delete = re.search(r'id="confirm-delete"[^>]*class="([^"]+)"', index)
    assert confirm_delete and "text-state-danger" in confirm_delete.group(1)


def test_status_danger_token_preserves_original_state_color():
    config = (PROJECT_ROOT / "tailwind.config.js").read_text(encoding="utf-8").lower()
    source = (PROJECT_ROOT / "app/static/tailwind.css").read_text(encoding="utf-8").lower()

    assert "dangerstatus" in config
    assert "#d6455d" in config
    assert "--state-danger-status: #d6455d" in source

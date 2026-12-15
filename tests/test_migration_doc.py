from pathlib import Path


def test_migration_doc_requires_stopping_old_tunnel():
    text = Path("docs/DEPLOY.md").read_text(encoding="utf-8")
    assert "other-tunnel" in text
    assert "down" in text


def test_migration_doc_requires_copying_config_and_credentials():
    text = Path("docs/DEPLOY.md").read_text(encoding="utf-8")
    assert "config.yml" in text
    assert ".json" in text


def test_readme_mentions_integrated_cloudflared_service():
    text = Path("README.md").read_text(encoding="utf-8")
    assert "cloudflared" in text

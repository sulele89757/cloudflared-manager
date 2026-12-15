from pathlib import Path


WORKFLOW = Path(".github/workflows/docker-publish.yml")


def test_ghcr_workflow_exists():
    assert WORKFLOW.is_file()


def test_ghcr_workflow_triggers_and_tags():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "name: Build and push GHCR image" in text
    assert "branches: [main]" in text
    assert "tags: ['*']" in text
    assert "packages: write" in text
    assert "ghcr.io/${{ github.repository }}" in text
    assert "type=raw,value=latest" in text
    assert "github.ref == 'refs/heads/main'" in text
    assert "type=ref,event=tag" in text

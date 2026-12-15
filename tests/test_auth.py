import json
import time

import pytest

from app.auth import (
    SessionManager,
    SetupTokenError,
    complete_setup,
    hash_password,
    is_setup_complete,
    load_or_create_session_secret,
    verify_password,
)


def test_complete_setup_rejects_wrong_token(tmp_path):
    with pytest.raises(SetupTokenError):
        complete_setup(tmp_path, "wrong", "expected", "long-password")


def test_password_hash_roundtrip():
    stored, salt = hash_password("long-password")
    assert "long-password" not in stored
    assert verify_password("long-password", stored, salt)
    assert not verify_password("bad", stored, salt)


def test_complete_setup_writes_password_file(tmp_path):
    complete_setup(tmp_path, "expected", "expected", "long-password")

    assert is_setup_complete(tmp_path)
    payload = json.loads((tmp_path / "admin.json").read_text(encoding="utf-8"))
    assert "long-password" not in payload["password_hash"]
    assert verify_password("long-password", payload["password_hash"], payload["salt"])


def test_session_roundtrip_and_tamper():
    manager = SessionManager("secret")
    cookie = manager.issue("admin", ttl_seconds=60)
    assert manager.verify(cookie) == "admin"
    assert manager.verify(cookie + "x") is None
    assert manager.verify("bad.cookie.value") is None


def test_expired_session_is_rejected():
    manager = SessionManager("secret")
    cookie = manager.issue("admin", ttl_seconds=-1)
    assert manager.verify(cookie) is None


def test_session_secret_is_persisted(tmp_path):
    first = load_or_create_session_secret(tmp_path)
    second = load_or_create_session_secret(tmp_path)
    assert first == second
    assert len(first) >= 32

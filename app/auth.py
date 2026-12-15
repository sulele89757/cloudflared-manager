from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path


PBKDF2_ITERATIONS = 200_000
MIN_PASSWORD_LENGTH = 12


class SetupTokenError(ValueError):
    """Raised when the one-time setup token does not match."""


class SetupAlreadyCompleteError(RuntimeError):
    """Raised when setup is attempted after the admin password exists."""


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    if salt is None:
        salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return digest.hex(), salt.hex()


def verify_password(password: str, stored_hash: str, salt_hex: str) -> bool:
    try:
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    candidate, _ = hash_password(password, salt)
    return hmac.compare_digest(candidate, stored_hash)


def _admin_path(data_dir: Path) -> Path:
    return data_dir / "admin.json"


def is_setup_complete(data_dir: Path) -> bool:
    path = _admin_path(data_dir)
    if not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(payload.get("password_hash") and payload.get("salt"))


def complete_setup(
    data_dir: Path, setup_token: str, expected_token: str, password: str
) -> None:
    if not hmac.compare_digest(setup_token, expected_token):
        raise SetupTokenError("invalid setup token")
    if is_setup_complete(data_dir):
        raise SetupAlreadyCompleteError("setup already complete")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"password must be at least {MIN_PASSWORD_LENGTH} characters"
        )

    data_dir.mkdir(parents=True, exist_ok=True)
    stored_hash, salt = hash_password(password)
    path = _admin_path(data_dir)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise SetupAlreadyCompleteError("setup already complete") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {"password_hash": stored_hash, "salt": salt},
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )


def load_or_create_session_secret(data_dir: Path) -> str:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / "session_secret"
    if path.is_file():
        secret = path.read_text(encoding="utf-8").strip()
        if secret:
            return secret
    secret = os.urandom(32).hex()
    path.write_text(secret + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return secret


class SessionManager:
    """HMAC-signed cookie session without server-side state."""

    def __init__(self, secret: str) -> None:
        self._secret = secret.encode("utf-8")

    def issue(self, username: str, ttl_seconds: int = 86400) -> str:
        expires_at = int(time.time()) + ttl_seconds
        payload = f"{username}.{expires_at}".encode("utf-8")
        encoded = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
        signature = self._sign(encoded)
        return f"{encoded}.{signature}"

    def verify(self, cookie: str) -> str | None:
        try:
            encoded, signature = cookie.rsplit(".", 1)
        except ValueError:
            return None
        if not hmac.compare_digest(self._sign(encoded), signature):
            return None
        try:
            padded = encoded + "=" * (-len(encoded) % 4)
            payload = base64.urlsafe_b64decode(padded).decode("utf-8")
            username, expires_at = payload.rsplit(".", 1)
            expiry = int(expires_at)
        except (ValueError, UnicodeDecodeError):
            return None
        if expiry <= int(time.time()):
            return None
        return username

    def _sign(self, encoded_payload: str) -> str:
        return hmac.new(
            self._secret, encoded_payload.encode("ascii"), hashlib.sha256
        ).hexdigest()

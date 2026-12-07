"""Password hashing and signed session tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

import jwt

from settings import get_settings

# OWASP's 2023 guidance for PBKDF2-HMAC-SHA256. The count is stored in each hash,
# so it can be raised later without invalidating existing passwords.
PASSWORD_ITERATIONS = 600_000
MIN_SECRET_LENGTH = 32
ALGORITHM = "HS256"


class AuthenticationError(ValueError):
    """The credential or session token is missing, invalid or expired."""


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def require_secret() -> str:
    secret = get_settings().auth_secret
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"AUTH_SECRET must be set to at least {MIN_SECRET_LENGTH} random characters.")
    return secret


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), _unb64(salt), int(iterations))
        return hmac.compare_digest(actual, _unb64(expected))
    except (ValueError, TypeError):
        return False


def create_access_token(user_id: str, email: str) -> tuple[str, int]:
    issued_at = int(time.time())
    expires_at = issued_at + get_settings().auth_token_ttl_seconds
    token = jwt.encode(
        {"sub": user_id, "email": email, "iat": issued_at, "exp": expires_at},
        require_secret(),
        algorithm=ALGORITHM,
    )
    return token, expires_at


def verify_access_token(token: str) -> dict:
    try:
        return jwt.decode(
            token,
            require_secret(),
            algorithms=[ALGORITHM],  # pinned, so "alg: none" tokens are rejected
            options={"require": ["sub", "exp"]},
        )
    except jwt.ExpiredSignatureError as error:
        raise AuthenticationError("Session expired. Please sign in again.") from error
    except jwt.InvalidTokenError as error:
        raise AuthenticationError("Invalid session token.") from error

import jwt
import pytest

import auth


def test_passwords_are_salted_and_verified():
    first, second = auth.hash_password("CorrectHorse1!"), auth.hash_password("CorrectHorse1!")
    assert first != second
    assert auth.verify_password("CorrectHorse1!", first)
    assert not auth.verify_password("wrong-password", first)
    assert not auth.verify_password("CorrectHorse1!", "not-a-hash")


def test_token_round_trip():
    token, expires_at = auth.create_access_token("usr_1", "a@b.co")
    claims = auth.verify_access_token(token)
    assert claims["sub"] == "usr_1" and claims["exp"] == expires_at


def test_tampered_token_is_rejected():
    token, _ = auth.create_access_token("usr_1", "a@b.co")
    header, payload, signature = token.split(".")
    forged = ".".join([header, payload, signature[:-2] + ("AA" if not signature.endswith("AA") else "BB")])
    with pytest.raises(auth.AuthenticationError):
        auth.verify_access_token(forged)


def test_expired_token_is_rejected(monkeypatch):
    monkeypatch.setenv("AUTH_TOKEN_TTL_HOURS", "-1")
    token, _ = auth.create_access_token("usr_1", "a@b.co")
    with pytest.raises(auth.AuthenticationError, match="expired"):
        auth.verify_access_token(token)


def test_unsigned_token_is_rejected():
    forged = jwt.encode({"sub": "usr_1", "exp": 9_999_999_999}, key=None, algorithm="none")
    with pytest.raises(auth.AuthenticationError):
        auth.verify_access_token(forged)


def test_weak_secret_fails_fast(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET", "short")
    with pytest.raises(RuntimeError, match="AUTH_SECRET"):
        auth.require_secret()
